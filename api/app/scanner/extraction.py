"""Section-aware, candidate-facing requirement extraction for the scanner.

The shared GLiNER runtime supplies spans and document chunking. This module
owns eligibility, provenance, requirement normalization, and importance; typed
concept spans alone are never promoted into requirements.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Protocol

from app.scanner.requirements import (
    AllExpression,
    AnyExpression,
    CandidateFacingKind,
    CandidateFacingSignal,
    CandidateSignalKind,
    CandidateSignalPolarity,
    CertificationConstraint,
    Concept,
    Constraint,
    ContextualModifierKind,
    DegreeConstraint,
    ExperienceDurationConstraint,
    Expectation,
    ExpectationKind,
    ExamplesExpression,
    ExpressionModifiers,
    ExpressionNode,
    GeographicEligibilityConstraint,
    ImportanceEvidence,
    ImportanceEvidenceKind,
    LanguageProficiencyConstraint,
    MinimumYearsConstraint,
    Requirement,
    RequirementContextualModifier,
    RequirementExtraction,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
    RequirementSource,
    SectionContext,
    SectionPurpose,
)
from app.scanner.constraint_matching import (
    parse_duration_allowed_sources,
    parse_numeric_thresholds,
    parse_work_authorization,
)
from app.services.relevance_taxonomy import ALIAS_TO_CANONICAL, TAXONOMY
from app.scanner.skills import SKILL_ALIASES, find_skill, is_known_skill
from app.services.requirement_extractor import (
    MODEL_LABELS,
    RequirementExtractionError,
    get_requirement_extractor,
)

logger = logging.getLogger(__name__)

SCANNER_EXTRACTOR_VERSION = "gliner2.5-structured-v16"
_MAX_REQUIREMENTS = 100
_EXAMPLE_LIST_RE = re.compile(r"(?<!\w)(?:such\s+as|e\.g\.?|for\s+example)(?!\w)", re.I)
_LIKE_EXAMPLE_RE = re.compile(
    r"\b(?:patterns?|tools?|frameworks?|methods?|approaches?|technologies|platforms?|"
    r"languages?|services?|libraries|providers)\s+(?P<marker>like)\b",
    re.I,
)
_INCLUDING_LIST_RE = re.compile(r"\bincluding\b", re.I)
_SCOPED_DOMAIN_RE = re.compile(
    r"\b(?P<head>(?:industry\s+)?(?:trends?|developments?|advances?|issues?|topics?|areas?|domains?|fields?|practices?))"
    r"\s+(?P<relation>in|across|related\s+to|regarding|around)\s+(?P<scope>[^.;!?]+)",
    re.I,
)
_REQUIREMENT_LABELS = frozenset({"candidate_requirement", "requirement", "preferred_requirement"})
_CONCEPT_LABELS = frozenset(
    {
        "hard_skill",
        "experience_requirement",
        "education_requirement",
        "certification_requirement",
        "responsibility",
        "quantitative_constraint",
        "domain_knowledge",
    }
)
_BULLET_RE = re.compile(r"(?m)^[ \t]*[-*•▪‣][ \t]+")
_NUMBERED_BULLET_RE = re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+")
_INDENTED_BULLET_RE = re.compile(r"(?m)^[ \t]{2,}(?=\S)")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])[ \t\r\n]+(?=[A-Z0-9])")
_ABBREVIATION_END_RE = re.compile(r"(?<!\w)(?:e\.g|i\.e|esp|jr|sr|dr|mr|ms|prof)\.$", re.I)
_NORMALIZE_RE = re.compile(r"[^\w+#./-]+", re.UNICODE)

_REQUIRED_RE = re.compile(
    r"\b(?:must(?:\s+have|\s+be able to)?|required|mandatory|essential|shall|"
    r"non[- ]negotiable|need to)\b",
    re.IGNORECASE,
)
_NEGATED_REQUIRED_RE = re.compile(
    r"\b(?:not\s+required|not\s+necessary|not\s+mandatory|not\s+(?:a\s+)?requirement|"
    r"not\s+needed)\b",
    re.IGNORECASE,
)
_PREFERRED_RE = re.compile(
    r"\b(?:preferred|preferably|nice\s+to\s+have|good\s+to\s+have|a\s+plus|bonus|"
    r"desirable|advantageous|beneficial|optional|(?:is|be|considered)\s+(?:an?\s+)?asset)\b",
    re.IGNORECASE,
)
_ELIGIBILITY_RE = re.compile(
    r"\b(?:authorized\s+to\s+work|work\s+authorization|eligible\s+to\s+work|"
    r"right\s+to\s+work|visa\s+sponsorship|work\s+permit|immigration\s+sponsorship|"
    r"sponsor(?:ship)?\s+(?:work\s+)?visas?|must\s+reside|must\s+be\s+located|"
    r"must\s+be\s+based\s+in|reside\s+in)\b",
    re.IGNORECASE,
)
_LOCATION_REQUIREMENT_RE = re.compile(
    r"\b(?:(?:you\s+)?(?:must|should|need\s+to|are\s+required\s+to)\s+)?"
    r"(?:be\s+)?(?:based|located|reside|live)\s+in\s+(?P<place>[^.;!?]+)",
    re.I,
)
_WORK_AUTH_COMPONENT_CUE_RE = re.compile(
    r"\b(?:authorized|authorised|eligible|right)\s+to\s+work\b|"
    r"\bwork\s+(?:authorization|permit)\b|\bvisa\s+sponsorship\b|"
    r"\bsponsor(?:s|ed|ing)?\s+(?:work\s+)?visas?\b",
    re.I,
)
_BANDWIDTH_SOURCE_RE = re.compile(
    r"\b(?:wired\s+)?(?:internet|network|broadband|connection|bandwidth|throughput)\b",
    re.I,
)
_BANDWIDTH_MEASURE_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:Gbps|Gbit/s|Mbps|Mbit/s|Kbps|Kbit/s)\b", re.I)
_EMPLOYER_SUBJECT_RE = re.compile(r"^\s*(?:we|our|the\s+company|the\s+employer)\b", re.I)
_EMPLOYER_BOILERPLATE_RE = re.compile(
    r"\b(?:is|are)\s+(?:an?\s+)?equal[- ]opportunity\s+employer\b|"
    r"\bwe\s+(?:provide|are\s+providing)\s+an?\s+accessible\s+candidate\s+experience\b|"
    r"\b(?:recognition|milestone)\b.{0,100}\b(?:awards?|collection)\b|"
    r"\b(?:our|local)\s+communities\b.{0,80}\bcharit(?:y|able)\b|"
    r"\b(?:our|the)\s+use\s+of\s+AI\s+does\s+not\s+replace\s+human\s+decision\s+making\b|"
    r"\b(?:these|our)\s+tools\b.{0,100}\b(?:screen|assess)\s+applications\b",
    re.I,
)
_CANDIDATE_RECRUITMENT_RE = re.compile(
    r"^\s*we\s+(?:are|['’]re)\s+(?:looking\s+for|seeking)\b|"
    r"^\s*we\s+(?:seek|require|expect)\s+(?:candidates?|applicants?|someone|people)\b",
    re.I,
)
_APPLICATION_STEP_RE = re.compile(
    r"^\s*(?:(?:(?:you|candidates?|applicants?)\s+(?:must|should|need\s+to|are\s+required\s+to)|"
    r"we\s+(?:expect|require|ask)\s+(?:candidates?|applicants?)\s+to)\s+)?"
    r"(?:apply\b(?=\s+(?:online|directly|for|via|through|on\b|to\s+be\s+considered))|"
    r"(?:submit|upload|send)\b(?=\s+(?:(?:your|an?|the)\s+)?(?:online\s+)?(?:application|resume|cv)\b))",
    re.I,
)
_EMPLOYER_PROSE_RE = re.compile(
    r"^\s*(?:you(?:['’]ll|\s+will)\s+(?:work\s+alongside|join|receive|find|have\s+access\s+to)|"
    r"you(?:['’]ll|\s+will)\s+be\s+(?:supported|provided|offered|given|equipped|rewarded)\b|"
    r"in\s+return\b|(?:we|our\s+team)\s+(?:(?:truly\s+)?believe|offer|provide|work|lead|value|celebrate|collaborate|expect|show|are\s+more\s+than)|"
    r"you(?:['’]ll|\s+will)\s+find\s+(?:a|an|the)\s+(?:team|workplace|company))",
    re.IGNORECASE,
)
_CANDIDATE_OBLIGATION_RE = re.compile(
    r"^\s*(?:to\s+be\s+considered[,\s]+)?(?:you\s+(?:must|need\s+to|have\s+to|are\s+required\s+to|should\s+have)|"
    r"you(?:['’]ll|\s+will)\s+(?:need\s+to|have\s+to))\b|"
    r"^\s*(?:candidates?|applicants?)\s+(?:must|need\s+to|are\s+required\s+to)\s+"
    r"(?:have|hold|possess|know|understand|demonstrate|be\s+able\s+to)\b|"
    r"^\s*(?:must\s+have|\d+\+?\s+years?\s+of\s+experience\s+required)\b",
    re.IGNORECASE,
)
_CANDIDATE_EXPECTATION_RE = re.compile(
    r"\b(?:you\s+(?:bring|enjoy|are\s+curious|are\s+motivated|may\s+be\s+early)|"
    r"strong\s+fundamentals|willingness\s+to|commitment\s+to|communication\s+skills|"
    r"willing\s+to|interest\s+in|curious\s+about)\b",
    re.IGNORECASE,
)
_CANDIDATE_JOB_ACTION_RE = re.compile(
    r"^\s*(?:as\s+(?:a|an|the)\s+[^,.;]{2,80},\s*)?"
    r"you(?:['’]ll|\s+will|\s+would)\s+"
    r"(?:assist|use|pair[- ]program|write|help|participate|design|build|"
    r"develop|deploy|test|debug|investigate|maintain|operate|lead|own|collaborate|"
    r"communicate|implement|create|work|contribute|support|deliver|manage)\b",
    re.I,
)
_ROLE_DUTY_RE = re.compile(r"^\s*(?:your\s+)?(?:duties|responsibilities)\s+(?:will\s+)?include\b", re.I)
_COORDINATED_ACTION_RE = re.compile(
    r"\b(?P<verb>advis(?:e|es|ed|ing)|analy[sz](?:e|es|ed|ing)|answer(?:s|ed|ing)?|"
    r"assess(?:es|ed|ing)?|audit(?:s|ed|ing)?|balance(?:s|d|ing)?|build(?:s|ing|ed)?|"
    r"calculat(?:e|es|ed|ing)|call(?:s|ed|ing)?|collect(?:s|ed|ing)?|communicat(?:e|es|ed|ing)|"
    r"conduct(?:s|ed|ing)?|coordinat(?:e|es|ed|ing)|creat(?:e|es|ed|ing)|deliver(?:s|ed|ing)?|"
    r"develop(?:s|ed|ing)?|design(?:s|ed|ing)?|document(?:s|ed|ing)?|evaluat(?:e|es|ed|ing)|explain(?:s|ed|ing)?|"
    r"forecast(?:s|ed|ing)?|gather(?:s|ed|ing)?|handle(?:s|d|ing)|identify(?:s|ied|ing)?|"
    r"implement(?:s|ed|ing)?|integrat(?:e|es|ed|ing)|improv(?:e|es|ed|ing)|investigat(?:e|es|ed|ing)|lead(?:s|ing)?|"
    r"maintain(?:s|ed|ing)?|manag(?:e|es|ed|ing)|monitor(?:s|ed|ing)?|negotiat(?:e|es|ed|ing)|"
    r"operat(?:e|es|ed|ing)|organ(?:ize|ise)(?:s|d|ing)?|partner(?:s|ed|ing)?|plan(?:s|ned|ning)?|"
    r"prepar(?:e|es|ed|ing)|process(?:es|ed|ing)?|provid(?:e|es|ed|ing)|reconcil(?:e|es|ed|ing)|"
    r"recommend(?:s|ed|ing)?|research(?:es|ed|ing)?|resolv(?:e|es|ed|ing)|respond(?:s|ed|ing)?|"
    r"review(?:s|ed|ing)?|schedul(?:e|es|ed|ing)|serv(?:e|es|ed|ing)|support(?:s|ed|ing)?|"
    r"test(?:s|ed|ing)?|track(?:s|ed|ing)?|troubleshoot(?:s|ed|ing)?|updat(?:e|es|ed|ing)|"
    r"verif(?:y|ies|ied|ying)|writ(?:e|es|ing)|wrote)\b",
    re.I,
)
_COORDINATED_ACTION_START_RE = re.compile(
    r"^\s*(?:(?:as\s+(?:a|an|the)\s+[^,]{1,100},\s*)?)"
    r"(?:to\s+|you(?:['’]ll|\s+(?:will|would|must|should|need\s+to))?\s+|"
    r"(?:your\s+)?(?:duties|responsibilities)\s+(?:will\s+)?include\s+|"
    r"(?:must|should|need\s+to)\s+)",
    re.I,
)
_CANDIDATE_CAPABILITY_RE = re.compile(
    r"^\s*you\s+can\s+(?:assist|write|design|build|develop|deploy|test|debug|"
    r"investigate|maintain|operate|lead|collaborate|communicate|implement|"
    r"create|solve|manage)\b",
    re.I,
)

_DIRECTED_PATTERNS: tuple[tuple[re.Pattern[str], float], ...] = (
    (_CANDIDATE_OBLIGATION_RE, 0.90),
    (_CANDIDATE_RECRUITMENT_RE, 0.82),
    (re.compile(r"^\s*you\s+(?:bring|possess|know|understand)\b|"
                r"^\s*you\s+have\s+(?:(?:\d+\+?\s+years?\s+of)|(?:an?\s+)?(?:experience|skills?|knowledge|ability|degree|certification))\b", re.I), 0.82),
    (_CANDIDATE_JOB_ACTION_RE, 0.82),
    (_ROLE_DUTY_RE, 0.82),
    (_CANDIDATE_CAPABILITY_RE, 0.82),
    (re.compile(r"^\s*(?:familiarity\s+with|experience\s+(?:working|operating)\s+in|experience\s+(?:with|in|of)|knowledge\s+of|"
                r"ability\s+to|able\s+to|proficien(?:t|cy)\s+(?:in|with)|interest\s+in|"
                r"awareness\s+of|aware\s+of|curiosity\s+about|bilingual\s+in|strong\s+\w+\s+skills|"
                r"demonstrated\s+interest|willing\s+to|(?:bachelor(?:['’]s)?|master(?:['’]s)?|doctoral)\s+degree|"
                r"certification\s+in|licensed\s+to)\b", re.I), 0.82),
    (re.compile(r"^\s*(?:assist|use|pair[- ]program|write|help|participate|design|"
                r"build|develop|deploy|test|debug|investigate|maintain|operate|lead|own|"
                r"collaborate|communicate|implement|create)\b", re.I), 0.76),
)

_EXPECTATION_CUES: tuple[tuple[re.Pattern[str], ExpectationKind, float], ...] = (
    (re.compile(r"\b(?:interest|interested)\s+in\s+(?:learning|developing)\b", re.I), ExpectationKind.DEVELOPMENTAL_INTEREST, 0.92),
    (re.compile(r"\bcuriosity\b", re.I), ExpectationKind.CURIOSITY, 0.92),
    (re.compile(r"\binterest\b", re.I), ExpectationKind.INTEREST, 0.90),
    (re.compile(r"\b(?:awareness|aware)\s+of\b", re.I), ExpectationKind.KNOWLEDGE, 0.88),
    (re.compile(r"\bbilingual\b|\bfluent\b", re.I), ExpectationKind.PROFICIENCY, 0.90),
    (re.compile(r"\bfamiliarity\b", re.I), ExpectationKind.FAMILIARITY, 0.92),
    (re.compile(r"\bexposure\s+to\b", re.I), ExpectationKind.FAMILIARITY, 0.86),
    (re.compile(r"\bproficien(?:t|cy)\b", re.I), ExpectationKind.PROFICIENCY, 0.92),
    (re.compile(r"\bexperience\b", re.I), ExpectationKind.PRIOR_EXPERIENCE, 0.90),
    (re.compile(r"\bwilling(?:ness)?\s+to\s+learn\b", re.I), ExpectationKind.WILLINGNESS_TO_LEARN, 0.94),
    (re.compile(r"\blearn\s+and\s+apply\b", re.I), ExpectationKind.DEMONSTRATED_APPLICATION, 0.92),
    (re.compile(r"\bknowledge\b", re.I), ExpectationKind.KNOWLEDGE, 0.88),
    (re.compile(r"\bability\s+to\b|\bable\s+to\b|\bcapable\s+of\b", re.I), ExpectationKind.ABILITY_TO_PERFORM, 0.90),
    (re.compile(r"\b(?:use|using|integrat(?:e|ing))\b", re.I), ExpectationKind.PRACTICAL_USE, 0.84),
    (re.compile(r"\b(?:participate|pair[- ]program|attend)\b", re.I), ExpectationKind.PARTICIPATION, 0.86),
    (re.compile(r"\b(?:write|build|design|develop|deploy|test|debug|investigate|maintain|implement|assist|help)\b", re.I), ExpectationKind.ABILITY_TO_PERFORM, 0.78),
    (re.compile(r"\bcommunication\s+skills\b", re.I), ExpectationKind.ABILITY_TO_PERFORM, 0.78),
)
_CONTEXTUAL_MODIFIER_PATTERNS: tuple[tuple[ContextualModifierKind, re.Pattern[str], float], ...] = (
    (ContextualModifierKind.GUIDANCE, re.compile(r"\bwith\s+guidance(?:\s+(?:from|of)\s+[^,.;]+)?", re.I), 0.92),
    (ContextualModifierKind.SUPERVISION, re.compile(r"\bunder\s+supervision\b", re.I), 0.92),
    (ContextualModifierKind.LEARNING_PURPOSE, re.compile(r"\bto\s+learn\s+[^,.;]+", re.I), 0.86),
)

_NUMBER_WORDS = {
    "zero": 0.0,
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
}
_NUMBER_TOKEN = r"(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)"
_DURATION_RE = re.compile(
    rf"\b(?P<approx>approximately|approx\.?|about|around|roughly)?\s*"
    rf"(?:(?P<qualifier>at\s+least|minimum(?:\s+of)?|more\s+than|over|up\s+to|less\s+than|fewer\s+than)\s+)?"
    rf"(?P<minimum>{_NUMBER_TOKEN})\s*"
    rf"(?:(?P<range>[-–—−]|to)\s*(?P<maximum>{_NUMBER_TOKEN}))?\s*"
    rf"(?P<plus>\+|or\s+more)?\s+years?\b",
    re.IGNORECASE,
)
_YEAR_RE = _DURATION_RE
_DEGREE_RE = re.compile(
    r"\b(?P<degree>ph\.?d\.?|doctorate|doctoral|master(?:['’]s)?|msc|m\.?s\.?|mba|"
    r"bachelor(?:['’]s)?|bsc|b\.?s\.?|b\.?a\.?|undergraduate|associate(?:['’]s)?|"
    r"high\s+school(?:\s+diploma)?|(?:college\s+|cegep\s+)?diploma|"
    r"(?:university|college)(?=\s+degree))\b",
    re.IGNORECASE,
)
_EQUIVALENT_EXPERIENCE_RE = re.compile(
    r"\bequivalent\s+(?:(?:practical|professional|work|relevant)\s+)?experience\b|"
    r"\bequivalent\s+combination\s+of\s+(?:education\s+and\s+)?experience\b",
    re.I,
)
_LANGUAGE_RE = re.compile(r"\b(?:bilingual|fluent|proficient|native|conversational)\b", re.I)
_LANGUAGE_NAMES = {"english", "french", "spanish", "german", "portuguese", "mandarin", "chinese", "arabic", "japanese"}
_CUSTOM_TERMS: tuple[tuple[str, str, str], ...] = (
    ("post-secondary education", "post-secondary education", "education"),
    ("software development experience", "software development experience", "experience"),
    ("microsoft cloud technologies", "Microsoft cloud technologies", "technical_skill"),
    ("microsoft cloud", "Microsoft cloud technologies", "technical_skill"),
    ("power platform", "Power Platform", "technical_skill"),
    ("microsoft 365", "Microsoft 365", "technical_skill"),
    ("azure devops", "Azure DevOps", "technical_skill"),
    ("powershell", "PowerShell", "technical_skill"),
    ("bash", "Bash", "technical_skill"),
    ("apis", "APIs", "technical_skill"),
    ("databases", "databases", "technical_skill"),
    ("web development frameworks", "web development frameworks", "technical_skill"),
    ("testing and quality assurance", "testing and quality assurance", "responsibility"),
    ("quality assurance", "quality assurance", "responsibility"),
    ("independently", "independent work", "behavioral"),
    ("collaboratively", "collaboration", "behavioral"),
    ("team environment", "team environment", "behavioral"),
    ("strong fundamentals", "software-development fundamentals", "behavioral"),
    ("willingness to ask thoughtful questions", "asking thoughtful questions", "behavioral"),
    ("commitment to building reliable, high-quality work", "reliable high-quality work", "behavioral"),
    ("willingness to ask questions", "asking thoughtful questions", "behavioral"),
    ("share progress openly", "open progress sharing", "behavioral"),
    ("proactive blocker communication", "proactive blocker communication", "behavioral"),
    ("client-facing", "client-facing work", "responsibility"),
    ("team-based", "team-based software work", "responsibility"),
    ("implementing with ai", "AI-assisted development", "technical_skill"),
    ("ai-assisted development", "AI-assisted development", "technical_skill"),
    ("ai tools", "AI tools", "technical_skill"),
    ("containerization", "containerization", "technical_skill"),
    ("containerisation", "containerization", "technical_skill"),
    ("monitoring", "monitoring", "technical_skill"),
    ("automated tests", "automated testing", "technical_skill"),
    ("automated testing", "automated testing", "technical_skill"),
    ("pair-programming", "pair programming", "responsibility"),
    ("pair-program", "pair programming", "responsibility"),
    ("standups", "standups", "responsibility"),
    ("demos", "demos", "responsibility"),
    ("retrospectives", "retrospectives", "responsibility"),
    ("full-stack developer", "full-stack development", "responsibility"),
    ("full stack developer", "full-stack development", "responsibility"),
    ("front-end", "front-end development", "responsibility"),
    ("back-end", "back-end development", "responsibility"),
    ("industry trends", "industry trends", "behavioral"),
    ("technology", "technology", "technical_skill"),
    ("performance", "software performance", "technical_skill"),
    ("english", "English", "language"),
    ("french", "French", "language"),
    ("spanish", "Spanish", "language"),
    ("german", "German", "language"),
    ("portuguese", "Portuguese", "language"),
    ("mandarin", "Mandarin", "language"),
    ("chinese", "Chinese", "language"),
    ("arabic", "Arabic", "language"),
    ("japanese", "Japanese", "language"),
)
_ACTION_LIST_RE = re.compile(r"\b(?:assist\s+in|help)\s+(?P<actions>[^.;]+?)\s+(?P<object>software\s+features?|bugs?|issues?)\b", re.I)
_ACTION_WORD_RE = re.compile(r"\b(?:design(?:ing)?|cod(?:e|ing)|test(?:ing)?|debug(?:ging)?|investigat(?:e|ing)|reproduc(?:e|ing)|resolv(?:e|ing))\b", re.I)
_PIPELINE_ACTION_TOKEN = r"(?:design|develop|deploy)(?:s|ed|ing)?"
_PIPELINE_ACTION_LIST_RE = re.compile(
    rf"\b(?P<actions>{_PIPELINE_ACTION_TOKEN}"
    rf"(?:(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+){_PIPELINE_ACTION_TOKEN})*)"
    rf"\s+(?=(?:LLM|large\s+language\s+model)(?:[- ]based)?\s+pipelines?\b)",
    re.I,
)
_PIPELINE_ACTION_RE = re.compile(rf"\b{_PIPELINE_ACTION_TOKEN}\b", re.I)
_SCALABILITY_ATTRIBUTE_RE = re.compile(
    r"\bscalable\b(?=.{0,80}\b(?:software|systems?|applications?|pipelines?)\b)",
    re.I,
)
_ACTION_NAMES = {
    "design": "software feature design",
    "designing": "software feature design",
    "code": "software feature implementation",
    "coding": "software feature implementation",
    "test": "software feature testing",
    "testing": "software feature testing",
    "debug": "software feature debugging",
    "debugging": "software feature debugging",
    "investigate": "bug investigation",
    "investigating": "bug investigation",
    "reproduce": "bug reproduction",
    "reproducing": "bug reproduction",
    "resolve": "bug resolution",
    "resolving": "bug resolution",
}


class EntityModel(Protocol):
    def extract_entities(self, text: str, labels: Mapping[str, str], **kwargs: Any) -> Mapping[str, Any]: ...


def configured_scanner_extractor_version(
    provider: object | None = None,
    *,
    contract_version: str = SCANNER_EXTRACTOR_VERSION,
) -> str | None:
    """Return the configured model and normalization contract without inference."""

    if provider is None:
        provider = get_requirement_extractor()
    model_name = getattr(provider, "model_name", None)
    if not isinstance(model_name, str):
        return None
    revision = getattr(provider, "revision", "default")
    return f"{model_name}@{revision}+{contract_version}"


@dataclass(frozen=True, slots=True)
class _EntitySpan:
    label: str
    text: str
    start: int | None
    end: int | None
    confidence: float


@dataclass(frozen=True, slots=True)
class _Section:
    title: str | None
    purpose: SectionPurpose
    confidence: float
    heading_start: int | None
    content_start: int
    end: int


@dataclass(frozen=True, slots=True)
class _Sentence:
    text: str
    start: int
    end: int
    section: _Section


@dataclass(frozen=True, slots=True)
class CandidateTextSegment:
    """A candidate-facing source span used by independent scanner branches."""

    text: str
    source_start: int
    source_end: int
    section_title: str | None
    section_purpose: SectionPurpose
    section_confidence: float


@dataclass(frozen=True, slots=True)
class _Component:
    concept: Concept
    start: int
    end: int
    label: str
    scope: str | None = None
    typed_constraints: tuple[Constraint, ...] = ()
    clause_text: str | None = None


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _heading_text(value: str) -> str:
    return value.strip().strip("# ").strip(" -*•▪‣\t").rstrip(":").strip()


def _purpose_for_heading(value: str | None) -> tuple[SectionPurpose, float]:
    if not value:
        return SectionPurpose.UNKNOWN, 0.35
    # Publisher questions and scoring weights decorate a section heading;
    # neither should discard the candidate context or its importance.
    heading = re.sub(r"\s*(?:[-–—:]\s*)?\(?\d+(?:\.\d+)?\s*%\)?\s*$", "", value)
    heading = re.sub(r"^.{1,70}\s+[-–—]\s+(?=(?:what|who|how)\b)", "", heading, flags=re.I)
    normalized = re.sub(r"[^\w]+", " ", _normalize(heading)).strip()
    normalized = re.sub(r"\byou (?:ll|will)\b", "youll", normalized)
    normalized = re.sub(r"\byou re\b", "youre", normalized)
    normalized = re.sub(r"\bwe re\b", "were", normalized)
    if re.search(r"\bin this role (?:youll|your responsibilities (?:will )?include)$", normalized):
        return SectionPurpose.CANDIDATE_RESPONSIBILITIES, 0.84
    if normalized in {"skills you need", "skills to succeed", "skills and qualifications you need"} or re.search(
        r"\bwe (?:d|would) love to work with you if you have$", normalized,
    ):
        return SectionPurpose.CANDIDATE_QUALIFICATIONS, 0.84
    if normalized.startswith(("as a ", "as an ")) and normalized.endswith(" youll"):
        return SectionPurpose.CANDIDATE_RESPONSIBILITIES, 0.82
    # Posting publishers commonly prefix section labels with "Job". Keep the
    # original title for provenance; normalize only its semantic lookup.
    normalized = re.sub(r"^job\s+(?=requirements?$|responsibilities$|qualifications?$|benefits$|duties\b)", "", normalized)
    if normalized in {"what youll do", "what youll be doing", "how youll succeed", "immediate responsibilities", "in this role youll", "your role", "the role", "day to day", "youll", "youll be expected to", "responsibilities", "key responsibilities", "your responsibilities", "what will you do", "duties", "duties in brief", "about the role"}:
        return SectionPurpose.CANDIDATE_RESPONSIBILITIES, 0.82 if normalized != "about the role" else 0.62
    if normalized in {
        "education", "education eligibility", "education and eligibility",
        "education and experience", "education requirements",
        "technical skills", "soft skills", "required skills", "required experience", "role requirements",
        "minimum requirements", "basic qualifications", "the skills you bring",
        "you are likely a strong fit if",
        "required competencies", "organization experience",
        "core capabilities technical skills",
        "core capabilities and technical skills", "core competencies",
        "skills and qualifications", "skills and experience",
        "must have", "must haves", "what youll need", "what you need",
        "what do you need to succeed",
        "what youll bring",
        "what were looking for", "what we are looking for", "what it takes to succeed",
        "what you bring",
        "what youll do",
        "what you will do",
        "what you bring to the team",
        "qualifications",
        "qualifications and experience",
        "requirements",
        "candidate requirements",
        "minimum qualifications",
        "required qualifications",
        "skills",
        "experience",
        "candidate profile",
        "your profile",
        "who you are",
        "about you",
    }:
        return SectionPurpose.CANDIDATE_QUALIFICATIONS, 0.84
    if heading != value and normalized in {"software development", "technical experience", "relevant experience"}:
        return SectionPurpose.CANDIDATE_QUALIFICATIONS, 0.82
    if normalized in {"what we expect", "candidate expectations", "expectations", "we value people who"}:
        return SectionPurpose.CANDIDATE_EXPECTATIONS, 0.80
    if normalized in {"preferred qualifications", "preferred skills", "nice to have", "nice to haves", "bonus qualifications", "desired qualifications", "preferred requirements"}:
        return SectionPurpose.CANDIDATE_PREFERENCES, 0.88
    if normalized in {"benefits", "benefits and perks", "compensation and benefits", "compensation benefits", "perks", "compensation", "salary", "total rewards", "your financial security", "financial security", "retirement benefits", "pension", "what s in it for you", "whats in it for you", "what is in it for you"}:
        return SectionPurpose.BENEFITS, 0.90
    if normalized in {"location", "locations", "location and work model", "work model", "work arrangement", "remote work", "where you work"}:
        return SectionPurpose.LOGISTICS, 0.90
    if normalized in {"application process", "assessment process", "interview process", "what you need to know", "applying is simple", "how to apply", "ready to join us", "apply", "application", "what happens once you apply", "what happens after you apply", "what happens when you apply"}:
        return SectionPurpose.APPLICATION_PROCESS, 0.88
    if normalized in {"legal", "equal opportunity", "equal employment opportunity", "privacy", "accessibility", "accommodation"}:
        return SectionPurpose.LEGAL, 0.88
    if normalized in {"about our team", "our team", "team", "team environment"}:
        return SectionPurpose.TEAM_DESCRIPTION, 0.88
    if normalized in {"what we offer", "what you get", "why join", "work with purpose", "grow in a high trust culture"}:
        return SectionPurpose.EMPLOYER_VALUE_PROPOSITION, 0.88
    if re.fullmatch(r"what [\w ]{1,50} offers", normalized) or normalized.startswith("benefits of "):
        return SectionPurpose.EMPLOYER_VALUE_PROPOSITION, 0.88
    if normalized in {"what we value", "our values", "inclusive by design"}:
        return SectionPurpose.COMPANY_VALUE_STATEMENT, 0.88
    if normalized.startswith(("about ", "why join", "working at ", "our mission", "who we are", "company overview", "company description")):
        return SectionPurpose.EMPLOYER_INFORMATION, 0.88
    return SectionPurpose.UNKNOWN, 0.45


def _is_heading(line: str) -> bool:
    title = _heading_text(line)
    if not title:
        return False
    purpose, confidence = _purpose_for_heading(title)
    if purpose is not SectionPurpose.UNKNOWN and confidence >= 0.6:
        return True
    # Short title-cased bullets (including a bare technology) are content.
    # Only a recognized section label above may override list formatting.
    if re.match(r"^(?:[ \t]{2,}|[ \t]*[-*•▪‣][ \t]+|[ \t]*\d+[.)][ \t]+)", line):
        return False
    if is_known_skill(title) or _normalize(title) in ALIAS_TO_CANONICAL:
        return False
    if line.rstrip().endswith(":") and len(title.split()) <= 12:
        return True
    if re.search(r"[.!?]", title) or len(title.split()) > 7:
        return False
    words = [word for word in title.split() if word[:1].isalpha()]
    return bool(words) and sum(word[:1].isupper() for word in words) / len(words) >= 0.8


def _sections(source: str) -> list[_Section]:
    headings: list[tuple[int, int, str, SectionPurpose, float]] = []
    for match in re.finditer(r"[^\n]+", source):
        if not _is_heading(match.group(0)):
            continue
        title = _heading_text(match.group(0))
        purpose, confidence = _purpose_for_heading(title)
        headings.append((match.start(), match.end(), title, purpose, confidence))

    if not headings:
        return [_Section(None, SectionPurpose.UNKNOWN, 0.35, None, 0, len(source))]

    sections: list[_Section] = []
    if headings[0][0] > 0 and source[: headings[0][0]].strip():
        sections.append(_Section(None, SectionPurpose.UNKNOWN, 0.35, None, 0, headings[0][0]))
    for index, (heading_start, heading_end, title, purpose, confidence) in enumerate(headings):
        content_start = heading_end
        while content_start < len(source) and source[content_start] in "\r\n":
            content_start += 1
        end = headings[index + 1][0] if index + 1 < len(headings) else len(source)
        sections.append(_Section(title, purpose, confidence, heading_start, content_start, end))
    return sections


def _trimmed_range(source: str, start: int, end: int, *, strip_bullet: bool = True) -> tuple[int, int]:
    while start < end and source[start].isspace():
        start += 1
    if strip_bullet and start < end and source[start] in "-*•▪‣":
        start += 1
        while start < end and source[start].isspace():
            start += 1
    elif strip_bullet:
        numbered_bullet = re.match(r"\d+[.)][ \t]+", source[start:end])
        if numbered_bullet:
            start += numbered_bullet.end()
    while end > start and source[end - 1].isspace():
        end -= 1
    return start, end


def _continues_previous_line(source: str, position: int, lower_bound: int) -> bool:
    previous_end = position - 1
    previous_start = source.rfind("\n", lower_bound, previous_end) + 1
    previous = source[previous_start:previous_end].rstrip()
    if not previous.strip():
        return False
    return bool(
        re.search(
            r"(?:[,;:(/]|\b(?:and|or|with|including|like|e\.g\.?|i\.e\.?|esp\.))$",
            previous,
            re.I,
        )
    )


def _sentence_ranges(source: str, section: _Section) -> list[_Sentence]:
    bullets = sorted(
        {
            *(
                match.start()
                for match in _BULLET_RE.finditer(source, section.content_start, section.end)
            ),
            *(
                match.start()
                for match in _NUMBERED_BULLET_RE.finditer(source, section.content_start, section.end)
            ),
            *(
                match.start()
                for match in _INDENTED_BULLET_RE.finditer(source, section.content_start, section.end)
                if not _continues_previous_line(source, match.start(), section.content_start)
            ),
        }
    )
    block_boundaries = [section.content_start]
    # Blank paragraphs are independent units even without punctuation or
    # explicit bullet glyphs. Offsets stay relative to the original posting.
    block_boundaries.extend(
        section.content_start + match.end()
        for match in re.finditer(r"\n[ \t]*\n+", source[section.content_start:section.end])
        if section.content_start + match.end() < section.end
    )
    block_boundaries.extend(position for position in bullets if position > section.content_start)
    block_boundaries.append(section.end)
    block_boundaries = sorted(set(block_boundaries))
    sentences: list[_Sentence] = []
    for block_start, block_end in zip(block_boundaries, block_boundaries[1:], strict=False):
        block = source[block_start:block_end]
        cursor = 0
        for boundary in _SENTENCE_BOUNDARY_RE.finditer(block):
            prefix = block[: boundary.start()]
            if _ABBREVIATION_END_RE.search(prefix):
                continue
            if prefix.count("(") > prefix.count(")"):
                continue
            start, end = _trimmed_range(source, block_start + cursor, block_start + boundary.start())
            if start < end:
                sentences.append(_Sentence(source[start:end], start, end, section))
            cursor = boundary.end()
        start, end = _trimmed_range(source, block_start + cursor, block_end)
        if start < end:
            sentences.append(_Sentence(source[start:end], start, end, section))
    return sentences


def _all_sentences(source: str) -> list[_Sentence]:
    result: list[_Sentence] = []
    for section in _sections(source):
        result.extend(_sentence_ranges(source, section))
    return result


def _example_marker(text: str) -> re.Match[str] | None:
    matches = [
        match
        for pattern in (_EXAMPLE_LIST_RE, _LIKE_EXAMPLE_RE, _INCLUDING_LIST_RE)
        if (match := pattern.search(text)) is not None
    ]
    return min(matches, key=lambda match: match.start("marker") if "marker" in match.re.groupindex else match.start()) if matches else None


def _example_marker_start(marker: re.Match[str]) -> int:
    return marker.start("marker") if "marker" in marker.re.groupindex else marker.start()


def _example_marker_end(marker: re.Match[str]) -> int:
    return marker.end("marker") if "marker" in marker.re.groupindex else marker.end()


def _coerce_confidence(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _find_span(source: str, value: str, cursor: int = 0) -> tuple[int | None, int | None]:
    start = source.find(value, cursor)
    if start < 0:
        folded_source = source.casefold()
        start = folded_source.find(value.casefold(), cursor)
    if start < 0:
        return None, None
    return start, start + len(value)


def _coerce_spans(source: str, raw: Mapping[str, Any] | Sequence[Any]) -> list[_EntitySpan]:
    if isinstance(raw, Mapping):
        entities = raw.get("entities", raw)
        if not isinstance(entities, Mapping):
            return []
        spans: list[_EntitySpan] = []
        for label, values in entities.items():
            if isinstance(values, (str, Mapping)):
                values = [values]
            if not isinstance(values, Sequence):
                continue
            cursor = 0
            for value in values:
                if isinstance(value, Mapping):
                    text = value.get("text")
                    start = value.get("start")
                    end = value.get("end")
                    confidence = value.get("confidence", value.get("score", 0.0))
                else:
                    text = value
                    start = end = None
                    confidence = 0.0
                if not isinstance(text, str) or not text.strip():
                    continue
                try:
                    start, end = int(start), int(end)
                except (TypeError, ValueError):
                    start = end = -1
                if start < 0 or end <= start or end > len(source) or _normalize(source[start:end]) != _normalize(text):
                    found_start, found_end = _find_span(source, text, cursor)
                    start, end = found_start if found_start is not None else -1, found_end if found_end is not None else -1
                if start >= 0 and end > start:
                    cursor = end
                    text = source[start:end]
                spans.append(
                    _EntitySpan(
                        label=str(label).casefold().replace("-", "_"),
                        text=text.strip(),
                        start=start if start >= 0 else None,
                        end=end if end > start else None,
                        confidence=_coerce_confidence(confidence),
                    )
                )
        return spans

    spans = []
    for raw_span in raw:
        if isinstance(raw_span, Mapping):
            label = raw_span.get("label")
            text = raw_span.get("text")
            start = raw_span.get("start")
            end = raw_span.get("end")
            confidence = raw_span.get("confidence", raw_span.get("score", 0.0))
        else:
            label = getattr(raw_span, "label", None)
            text = getattr(raw_span, "text", None)
            start = getattr(raw_span, "start", None)
            end = getattr(raw_span, "end", None)
            confidence = getattr(raw_span, "confidence", 0.0)
        if not isinstance(label, str) or not isinstance(text, str):
            continue
        try:
            start, end = int(start), int(end)
        except (TypeError, ValueError):
            start = end = -1
        if (
            start < 0
            or end <= start
            or end > len(source)
            or _normalize(source[start:end]) != _normalize(text)
        ):
            found_start, found_end = _find_span(source, text)
            start, end = (
                (found_start, found_end)
                if found_start is not None and found_end is not None
                else (None, None)
            )
        else:
            text = source[start:end]
        spans.append(
            _EntitySpan(
                label.casefold().replace("-", "_"),
                source[start:end] if start is not None and end is not None else text.strip(),
                start,
                end,
                _coerce_confidence(confidence),
            )
        )
    return spans


def _overlaps(span: _EntitySpan, sentence: _Sentence) -> bool:
    return span.start is not None and span.end is not None and max(0, min(span.end, sentence.end) - max(span.start, sentence.start)) > 0


def _directed_signal(text: str) -> tuple[str, float] | None:
    for pattern, confidence in _DIRECTED_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0), confidence
    action = _direct_action_clause(text)
    if action:
        return action.group(0), 0.74
    return None


def _direct_action_clause(text: str) -> re.Match[str] | None:
    """Find a role action only when grammar makes its candidate subject clear."""

    action = _COORDINATED_ACTION_RE.search(text)
    if action is None:
        return None
    prefix = text[: action.start()]
    if not prefix.strip() or _COORDINATED_ACTION_START_RE.fullmatch(prefix):
        return action
    return None


def _candidate_facing_kind(sentence: _Sentence) -> CandidateFacingKind:
    """Classify a sentence before its concepts are promoted.

    Section context is authoritative for employer copy, but an explicit
    candidate obligation (for example, ``you must``) can still override a
    generic company section.  This keeps the classifier reusable across
    postings instead of keying it to one employer's wording.
    """

    text = sentence.text
    purpose = sentence.section.purpose
    explicit_required_language = bool(_CANDIDATE_OBLIGATION_RE.search(text) or _ELIGIBILITY_RE.search(text))
    if _APPLICATION_STEP_RE.search(text):
        return CandidateFacingKind.EMPLOYER_DESCRIPTION
    if explicit_required_language:
        return CandidateFacingKind.CANDIDATE_REQUIREMENT
    if _EMPLOYER_SUBJECT_RE.search(text) and not _CANDIDATE_RECRUITMENT_RE.search(text):
        return CandidateFacingKind.EMPLOYER_DESCRIPTION
    if _CANDIDATE_RECRUITMENT_RE.search(text):
        return CandidateFacingKind.CANDIDATE_REQUIREMENT
    if _EMPLOYER_PROSE_RE.search(text):
        if text.casefold().startswith("in return"):
            return CandidateFacingKind.EMPLOYER_VALUE_PROPOSITION
        if "team" in text.casefold() or "work alongside" in text.casefold():
            return CandidateFacingKind.TEAM_DESCRIPTION
        return CandidateFacingKind.EMPLOYER_VALUE_PROPOSITION
    if _CANDIDATE_JOB_ACTION_RE.search(text) or _ROLE_DUTY_RE.search(text):
        return CandidateFacingKind.JOB_RESPONSIBILITY
    if _direct_action_clause(text):
        return CandidateFacingKind.JOB_RESPONSIBILITY
    if re.search(r"\bwe\s+are\s+looking\s+for\s+(?:someone|a\s+candidate)\b|\byou\s+should\s+have\b", text, re.I):
        return CandidateFacingKind.CANDIDATE_REQUIREMENT
    if re.search(r"\byou\s+will\s+be\s+responsible\s+for\b", text, re.I):
        return CandidateFacingKind.JOB_RESPONSIBILITY
    if sentence.section.purpose is SectionPurpose.CANDIDATE_PREFERENCES:
        return CandidateFacingKind.CANDIDATE_PREFERENCE
    if sentence.section.purpose is SectionPurpose.CANDIDATE_RESPONSIBILITIES:
        return CandidateFacingKind.JOB_RESPONSIBILITY
    if sentence.section.purpose in {
        SectionPurpose.CANDIDATE_QUALIFICATIONS,
        SectionPurpose.CANDIDATE_EXPECTATIONS,
    }:
        if _CANDIDATE_EXPECTATION_RE.search(text) or sentence.section.purpose is SectionPurpose.CANDIDATE_EXPECTATIONS:
            return CandidateFacingKind.CANDIDATE_EXPECTATION
        return CandidateFacingKind.CANDIDATE_REQUIREMENT
    non_candidate_section = purpose in {
        SectionPurpose.EMPLOYER_INFORMATION,
        SectionPurpose.TEAM_DESCRIPTION,
        SectionPurpose.EMPLOYER_VALUE_PROPOSITION,
        SectionPurpose.COMPANY_VALUE_STATEMENT,
        SectionPurpose.BENEFITS,
        SectionPurpose.APPLICATION_PROCESS,
        SectionPurpose.LEGAL,
    }
    if _CANDIDATE_RECRUITMENT_RE.search(text) or (_directed_signal(text) and not non_candidate_section):
        return CandidateFacingKind.CANDIDATE_REQUIREMENT
    if sentence.section.purpose is SectionPurpose.TEAM_DESCRIPTION:
        return CandidateFacingKind.TEAM_DESCRIPTION
    if sentence.section.purpose is SectionPurpose.EMPLOYER_VALUE_PROPOSITION:
        return CandidateFacingKind.EMPLOYER_VALUE_PROPOSITION
    if sentence.section.purpose is SectionPurpose.COMPANY_VALUE_STATEMENT:
        return CandidateFacingKind.COMPANY_VALUE_STATEMENT
    if sentence.section.purpose is SectionPurpose.BENEFITS:
        return CandidateFacingKind.BENEFIT
    if sentence.section.purpose is SectionPurpose.EMPLOYER_INFORMATION:
        return CandidateFacingKind.EMPLOYER_DESCRIPTION
    return CandidateFacingKind.EMPLOYER_DESCRIPTION


def _is_hard_non_candidate(sentence: _Sentence) -> bool:
    return bool(
        _APPLICATION_STEP_RE.search(sentence.text)
        or _EMPLOYER_BOILERPLATE_RE.search(sentence.text)
        or re.search(
            r"\b(?:this|our|the)\s+program\s+(?:prepares|equips|supports|offers)\s+you\b|"
            r"\b(?:accelerate|broaden)\s+your\s+(?:growth|career)\b|"
            r"\b(?:attend(?:ing)?|join)\b.{0,80}\b(?:networking|exclusive\s+events)\b",
            sentence.text, re.I,
        )
        or (
            (_EMPLOYER_SUBJECT_RE.search(sentence.text) or _EMPLOYER_PROSE_RE.search(sentence.text))
            and not _CANDIDATE_RECRUITMENT_RE.search(sentence.text)
            and not _CANDIDATE_OBLIGATION_RE.search(sentence.text)
            and not _ELIGIBILITY_RE.search(sentence.text)
        )
    )


def _candidate_eligibility(sentence: _Sentence, spans: Sequence[_EntitySpan]) -> tuple[bool, float, list[CandidateFacingSignal]]:
    purpose = sentence.section.purpose
    classification = _candidate_facing_kind(sentence)
    explicit = [span for span in spans if span.label in _REQUIREMENT_LABELS and _overlaps(span, sentence)]
    directed = _directed_signal(sentence.text)
    eligibility_language = _ELIGIBILITY_RE.search(sentence.text)
    hard_non_candidate = _is_hard_non_candidate(sentence)

    non_candidate_section = purpose in {
        SectionPurpose.EMPLOYER_INFORMATION,
        SectionPurpose.TEAM_DESCRIPTION,
        SectionPurpose.EMPLOYER_VALUE_PROPOSITION,
        SectionPurpose.COMPANY_VALUE_STATEMENT,
        SectionPurpose.BENEFITS,
        SectionPurpose.APPLICATION_PROCESS,
        SectionPurpose.LEGAL,
    }
    has_candidate_directive = bool(
        _CANDIDATE_OBLIGATION_RE.search(sentence.text)
        or _CANDIDATE_RECRUITMENT_RE.search(sentence.text)
        or _CANDIDATE_JOB_ACTION_RE.search(sentence.text)
        or _ROLE_DUTY_RE.search(sentence.text)
        or _direct_action_clause(sentence.text)
    )
    if _APPLICATION_STEP_RE.search(sentence.text):
        return False, sentence.section.confidence, []
    if (
        non_candidate_section
        and not eligibility_language
        and not has_candidate_directive
    ):
        return False, sentence.section.confidence, [
            CandidateFacingSignal(
                kind=CandidateSignalKind.SECTION_CONTEXT,
                polarity=CandidateSignalPolarity.OPPOSES,
                confidence=sentence.section.confidence,
                source_text=sentence.section.title or "non-candidate section",
            )
        ]

    if hard_non_candidate or classification in {
        CandidateFacingKind.EMPLOYER_DESCRIPTION,
        CandidateFacingKind.TEAM_DESCRIPTION,
        CandidateFacingKind.EMPLOYER_VALUE_PROPOSITION,
        CandidateFacingKind.BENEFIT,
        CandidateFacingKind.COMPANY_VALUE_STATEMENT,
    }:
        return False, max(sentence.section.confidence, 0.9), [
            CandidateFacingSignal(
                kind=CandidateSignalKind.SECTION_CONTEXT,
                polarity=CandidateSignalPolarity.OPPOSES,
                confidence=max(sentence.section.confidence, 0.9),
                source_text=sentence.section.title or sentence.text[:160],
            )
        ]

    # A model requirement span only corroborates independent evidence. Its
    # label cannot turn employer copy or application instructions into a CV
    # requirement when the section and sentence supply no candidate signal.
    if not directed and not eligibility_language and purpose not in {
        SectionPurpose.CANDIDATE_RESPONSIBILITIES,
        SectionPurpose.CANDIDATE_QUALIFICATIONS,
        SectionPurpose.CANDIDATE_EXPECTATIONS,
        SectionPurpose.CANDIDATE_PREFERENCES,
    }:
        return False, sentence.section.confidence, []

    signals: list[CandidateFacingSignal] = []
    positive_scores: list[float] = []
    for span in explicit:
        positive_scores.append(max(0.58, span.confidence))
        signals.append(
            CandidateFacingSignal(
                kind=CandidateSignalKind.REQUIREMENT_MODEL_SPAN,
                polarity=CandidateSignalPolarity.SUPPORTS,
                confidence=max(0.58, span.confidence),
                source_text=span.text,
            )
        )
    if directed:
        signal_text, confidence = directed
        positive_scores.append(confidence)
        signals.append(
            CandidateFacingSignal(
                kind=CandidateSignalKind.CANDIDATE_DIRECTED_LANGUAGE,
                polarity=CandidateSignalPolarity.SUPPORTS,
                confidence=confidence,
                source_text=signal_text,
            )
        )
    if purpose in {
        SectionPurpose.CANDIDATE_RESPONSIBILITIES,
        SectionPurpose.CANDIDATE_QUALIFICATIONS,
        SectionPurpose.CANDIDATE_EXPECTATIONS,
        SectionPurpose.CANDIDATE_PREFERENCES,
    }:
        positive_scores.append(sentence.section.confidence * 0.65)
        if sentence.section.confidence >= 0.80:
            # High-confidence candidate sections are already a strong
            # sentence-level signal. This admits indented posting bullets
            # when a model did not emit a span, without admitting prose from
            # employer/team sections.
            positive_scores.append(0.60)
        signals.append(
            CandidateFacingSignal(
                kind=CandidateSignalKind.SECTION_CONTEXT,
                polarity=CandidateSignalPolarity.SUPPORTS,
                confidence=sentence.section.confidence,
                source_text=sentence.section.title or "candidate-facing section",
            )
        )

        # A typed skill/responsibility span is useful together with a known
        # candidate-facing section, but must not admit a sentence by itself.
        concept_spans = [
            span
            for span in spans
            if span.label in _CONCEPT_LABELS and _overlaps(span, sentence)
        ]
        for span in concept_spans:
            concept_score = max(0.25, min(0.45, span.confidence * 0.45))
            positive_scores.append(concept_score)
            signals.append(
                CandidateFacingSignal(
                    kind=CandidateSignalKind.CONCEPT_IN_CANDIDATE_SECTION,
                    polarity=CandidateSignalPolarity.SUPPORTS,
                    confidence=concept_score,
                    source_text=span.text,
                )
            )

    if purpose in {
        SectionPurpose.EMPLOYER_INFORMATION,
        SectionPurpose.TEAM_DESCRIPTION,
        SectionPurpose.EMPLOYER_VALUE_PROPOSITION,
        SectionPurpose.COMPANY_VALUE_STATEMENT,
        SectionPurpose.BENEFITS,
        SectionPurpose.LOGISTICS,
        SectionPurpose.APPLICATION_PROCESS,
        SectionPurpose.LEGAL,
    } and not eligibility_language:
        opposition = sentence.section.confidence * 0.20
        signals.append(
            CandidateFacingSignal(
                kind=CandidateSignalKind.SECTION_CONTEXT,
                polarity=CandidateSignalPolarity.OPPOSES,
                confidence=sentence.section.confidence,
                source_text=sentence.section.title or "non-candidate section",
            )
        )
    else:
        opposition = 0.0

    if not positive_scores:
        return False, max(0.0, opposition), signals
    combined = 1.0
    for score in positive_scores:
        combined *= 1.0 - min(1.0, score)
    combined = 1.0 - combined
    confidence = max(0.0, min(1.0, combined - opposition))
    # A location/work-authorization statement is a separate eligibility fact,
    # even when it appears under logistics or legal headings.
    if eligibility_language:
        signals.append(
            CandidateFacingSignal(
                kind=CandidateSignalKind.SENTENCE_CLASSIFIER,
                polarity=CandidateSignalPolarity.SUPPORTS,
                confidence=0.88,
                source_text=eligibility_language.group(0),
            )
        )
        confidence = max(confidence, 0.75)
    return confidence >= 0.58, confidence, signals


def candidate_facing_segments(source: str) -> list[CandidateTextSegment]:
    """Return candidate-facing text spans without consulting semantic output.

    This is deliberately an independent, deterministic path for lexical term
    inventory. It shares section/sentence boundaries and boilerplate rules,
    but it does not consume requirement extraction results or GLiNER concepts.
    """

    segments: list[CandidateTextSegment] = []
    for sentence in _all_sentences(source):
        eligible, _confidence, _signals = _candidate_eligibility(sentence, ())
        if (
            not eligible
            and sentence.section.purpose
            in {
                SectionPurpose.CANDIDATE_RESPONSIBILITIES,
                SectionPurpose.CANDIDATE_QUALIFICATIONS,
                SectionPurpose.CANDIDATE_PREFERENCES,
            }
            and not _is_hard_non_candidate(sentence)
        ):
            # The lexical inventory needs candidate-section text even when a
            # sentence has no requirement verb or semantic requirement span.
            eligible = True
        if not eligible:
            continue
        segments.append(
            CandidateTextSegment(
                text=sentence.text,
                source_start=sentence.start,
                source_end=sentence.end,
                section_title=sentence.section.title,
                section_purpose=sentence.section.purpose,
                section_confidence=sentence.section.confidence,
            )
        )
    return segments


def _taxonomy_components(text: str, base: int) -> list[_Component]:
    folded = text.casefold()
    matches: list[tuple[int, int, str]] = []
    for canonical in SKILL_ALIASES:
        surface = find_skill(text, canonical)
        if surface:
            start = text.find(surface)
            matches.append((start, start + len(surface), canonical))
    for alias, canonical in sorted(ALIAS_TO_CANONICAL.items(), key=lambda item: (-len(item[0]), item[0])):
        if canonical in SKILL_ALIASES:
            continue
        for match in re.finditer(rf"(?<![\w+#]){re.escape(alias.casefold())}(?![\w+#])", folded):
            matches.append((match.start(), match.end(), canonical))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    selected: list[tuple[int, int, str]] = []
    canonical_seen: set[str] = set()
    for match in matches:
        start, end, canonical = match
        if canonical in canonical_seen:
            continue
        if any(start < existing_end and end > existing_start for existing_start, existing_end, _ in selected):
            continue
        selected.append(match)
        canonical_seen.add(canonical)

    components: list[_Component] = []
    for start, end, canonical in selected:
        family = TAXONOMY.get(canonical, ("other", ()))[0]
        components.append(
            _Component(
                concept=Concept(
                    name=canonical,
                    canonical_id=canonical,
                    family=family,
                    source_text=text[start:end],
                    confidence=0.68,
                ),
                start=base + start,
                end=base + end,
                label=family,
            )
        )
    return components


def _custom_components(text: str, base: int, *, ignore_before: int = 0) -> list[_Component]:
    matches: list[tuple[int, int, str, str]] = []
    folded = text.casefold()
    for alias, canonical, family in sorted(_CUSTOM_TERMS, key=lambda item: (-len(item[0]), item[0])):
        for match in re.finditer(rf"(?<![\w]){re.escape(alias.casefold())}(?![\w])", folded):
            if match.start() >= ignore_before:
                matches.append((match.start(), match.end(), canonical, family))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    selected: list[tuple[int, int, str, str]] = []
    names: set[str] = set()
    for item in matches:
        start, end, name, _family = item
        if _normalize(name) in names:
            continue
        if any(start < previous_end and end > previous_start for previous_start, previous_end, _, _ in selected):
            continue
        selected.append(item)
        names.add(_normalize(name))
    return [
        _Component(
            concept=Concept(
                name=name,
                canonical_id=f"scanner:{_normalize(name).replace(' ', '_')}",
                family=family,
                source_text=text[start:end],
                confidence=0.72,
            ),
            start=base + start,
            end=base + end,
            label="bounded_lexicon",
        )
        for start, end, name, family in selected
    ]


def _action_components(sentence: _Sentence, *, ignore_before: int = 0) -> list[_Component]:
    action_list = _ACTION_LIST_RE.search(sentence.text)
    if not action_list:
        return []
    region_start = action_list.start("actions")
    components: list[_Component] = []
    for match in _ACTION_WORD_RE.finditer(action_list.group("actions")):
        local_start = region_start + match.start()
        local_end = region_start + match.end()
        if local_start < ignore_before:
            continue
        action = match.group(0).casefold()
        name = _ACTION_NAMES[action]
        object_name = "software features" if "software feature" in name else "bugs"
        components.append(
            _Component(
                concept=Concept(
                    name=name,
                    canonical_id=f"scanner:{name.replace(' ', '_')}",
                    family="responsibility",
                    source_text=f"{match.group(0)} {object_name}",
                    confidence=0.72,
                ),
                start=sentence.start + local_start,
                end=sentence.start + local_end,
                label="action_component",
            )
        )
    return components


def _coordinated_action_components(
    sentence: _Sentence,
    *,
    ignore_before: int = 0,
) -> list[_Component]:
    """Split coordinated duty predicates into source-backed atomic clauses.

    The parser only acts when two recognized predicates are joined by an
    ordinary list connector. It preserves each predicate's object phrase and
    leaves AND/OR interpretation to ``_relation_tree`` using source offsets.
    """

    if _direct_action_clause(sentence.text) is None:
        return []
    examples = re.search(r"\b(?:including|such\s+as|for\s+example|e\.g\.)\b", sentence.text, re.I)
    matches = [
        match
        for match in _COORDINATED_ACTION_RE.finditer(sentence.text)
        if match.start() >= ignore_before
        and (examples is None or match.start() < examples.start())
    ]
    if len(matches) < 2:
        return []

    groups: list[list[re.Match[str]]] = []
    current: list[re.Match[str]] = [matches[0]]
    for previous, candidate in zip(matches, matches[1:], strict=False):
        gap = sentence.text[previous.end() : candidate.start()]
        if re.search(r"(?:,\s*(?:(?:and|or)\s*)?|\s+(?:and|or)\s+|;\s*)$", gap, re.I):
            current.append(candidate)
        else:
            if len(current) > 1:
                groups.append(current)
            current = [candidate]
    if len(current) > 1:
        groups.append(current)
    if not groups:
        return []

    components: list[_Component] = []
    connector = re.compile(r",\s*(?:(?:and|or)\s*)?|\s+(?:and|or)\s+|;\s*", re.I)
    for group in groups:
        if group[0] is not matches[0]:
            # Lists of means after "by ..." or other subordinate wording are
            # part of their umbrella activity, not new independent duties.
            continue
        # Coordinated verbs can share one object ("write and maintain tests").
        # Splitting that form would manufacture a meaningless "write" leaf.
        if any(not connector.sub(" ", sentence.text[left.end():right.start()]).strip()
               for left, right in zip(group, group[1:])):
            continue
        for index, match in enumerate(group):
            start = match.start()
            end = len(sentence.text.rstrip(" \t,;:"))
            if index + 1 < len(group):
                gap_start = match.end()
                gap_end = group[index + 1].start()
                connectors = list(connector.finditer(sentence.text[gap_start:gap_end]))
                if not connectors:
                    continue
                end = gap_start + connectors[-1].start()
            while end > start and sentence.text[end - 1] in " \t,;:":
                end -= 1
            if end <= start:
                continue
            phrase = sentence.text[start:end].strip()
            if not phrase or len(phrase) > 300:
                continue
            components.append(
                _Component(
                    concept=Concept(
                        name=phrase,
                        canonical_id=f"scanner:duty_{_normalize(phrase).replace(' ', '_')}"[:200],
                        family="responsibility",
                        source_text=phrase,
                        confidence=0.72,
                    ),
                    start=sentence.start + start,
                    end=sentence.start + end,
                    label="coordinated_action",
                )
            )
    return components


def _pipeline_delivery_components(
    sentence: _Sentence,
    *,
    ignore_before: int = 0,
) -> list[_Component]:
    delivery_list = _PIPELINE_ACTION_LIST_RE.search(sentence.text)
    if delivery_list is None:
        return []
    components: list[_Component] = []
    for match in _PIPELINE_ACTION_RE.finditer(delivery_list.group("actions")):
        start = delivery_list.start("actions") + match.start()
        end = delivery_list.start("actions") + match.end()
        if start < ignore_before:
            continue
        verb = match.group(0).casefold()
        canonical = (
            "pipeline design"
            if verb.startswith("design")
            else "pipeline development"
            if verb.startswith("develop")
            else "pipeline deployment"
        )
        components.append(
            _Component(
                concept=Concept(
                    name=canonical,
                    canonical_id=canonical,
                    family="responsibility",
                    source_text=match.group(0),
                    confidence=0.82,
                ),
                start=sentence.start + start,
                end=sentence.start + end,
                label="pipeline_delivery_action",
            )
        )
    return components


def _qualified_semantic_components(
    sentence: _Sentence,
    *,
    ignore_before: int = 0,
) -> list[_Component]:
    components: list[_Component] = []
    for match in _SCALABILITY_ATTRIBUTE_RE.finditer(sentence.text):
        if match.start() < ignore_before:
            continue
        components.append(
            _Component(
                concept=Concept(
                    name="system scalability",
                    canonical_id="system scalability",
                    family="hard_skill",
                    source_text=match.group(0),
                    confidence=0.78,
                ),
                start=sentence.start + match.start(),
                end=sentence.start + match.end(),
                label="qualified_semantic_attribute",
            )
        )
    return components


def _derived_component(
    sentence: _Sentence,
    name: str,
    family: str,
    start: int,
    end: int,
    *,
    confidence: float = 0.68,
    source_text: str | None = None,
) -> _Component:
    return _Component(
        concept=Concept(
            name=name[:300],
            canonical_id=f"scanner:{_normalize(name).replace(' ', '_')}"[:200] if len(name) <= 300 else None,
            family=family,
            source_text=(source_text or sentence.text[start - sentence.start : end - sentence.start])[:2_000],
            confidence=confidence if len(name) <= 300 else 0.25,
        ),
        start=start,
        end=end,
        label="derived_semantic_component",
    )


def _typed_constraint_components(sentence: _Sentence) -> list[_Component]:
    """Create isolated leaves for deterministic eligibility and bandwidth facts."""

    components: list[_Component] = []
    authorization = parse_work_authorization(sentence.text, "constraint-source")
    if authorization is not None and not re.search(
        r"^\s*(?:(?:you|candidates?|applicants?)\s+)?"
        r"(?:(?:must|should|already|be|are|have|hold|legally|the)\s+)*"
        r"(?:authori[sz]ed|eligible|right\s+to\s+work|work\s+(?:authorization|permit)|visa\s+sponsorship)\b",
        sentence.text, re.I,
    ):
        authorization = None
    if re.search(r"\b(?:authorization|permit)\s+(?:is\s+)?not\s+required\b", sentence.text, re.I):
        authorization = None
    if authorization is not None:
        cue = _WORK_AUTH_COMPONENT_CUE_RE.search(sentence.text)
        if cue is not None:
            start = cue.start()
            end = cue.end()
            if authorization.jurisdiction:
                jurisdiction_match = re.search(
                    r"\b(?:United\s+States|U\.S\.?|USA|Canada|United\s+Kingdom|U\.K\.?|"
                    r"Australia|New\s+Zealand|Ireland|Germany|France)\b",
                    sentence.text[cue.end() :],
                    re.I,
                )
                if jurisdiction_match is not None:
                    end = max(end, cue.end() + jurisdiction_match.end())
            if authorization.sponsorship_available is not None:
                sponsor = re.search(r"\b(?:visa\s+)?sponsorship\b", sentence.text[cue.end() :], re.I)
                if sponsor is not None:
                    end = max(end, cue.end() + sponsor.end())
            source_text = sentence.text[start:end].strip()
            if source_text:
                components.append(
                    _Component(
                        concept=Concept(
                            name="work authorization eligibility",
                            canonical_id="constraint:work_authorization",
                            family="eligibility",
                            source_text=source_text,
                            confidence=0.90,
                        ),
                        start=sentence.start + start,
                        end=sentence.start + end,
                        label="typed_constraint",
                        typed_constraints=(authorization,),
                    )
                )

    location = _LOCATION_REQUIREMENT_RE.search(sentence.text)
    if location is not None:
        prefix = sentence.text[:location.start()].strip()
        explicit_modal = re.match(r"(?:you\s+)?(?:must|should|need\s+to|are\s+required\s+to)\b", location.group(0), re.I)
        if prefix and prefix.casefold() not in {"candidates", "applicants", "candidate", "applicant"} and not (
            explicit_modal and re.search(r"\band\s*$", prefix, re.I)
        ):
            location = None
    if location is not None:
        place_end = location.end("place")
        place = sentence.text[location.start("place") : place_end].strip(" ,;:")
        next_clause_starts = [
            match.start()
            for pattern in (_WORK_AUTH_COMPONENT_CUE_RE, _COORDINATED_ACTION_RE)
            for match in pattern.finditer(place)
            if re.search(r"\b(?:and|but)\s+$", place[: match.start()], re.I)
        ]
        if next_clause_starts:
            place_end = location.start("place") + min(next_clause_starts)
            place = sentence.text[location.start("place") : place_end].strip(" ,;:")
        if place:
            start = location.start()
            end = location.start("place") + len(place)
            components.append(
                _Component(
                    concept=Concept(
                        name="geographic eligibility",
                        canonical_id="constraint:geographic_eligibility",
                        family="eligibility",
                        source_text=sentence.text[start:end],
                        confidence=0.88,
                    ),
                    start=sentence.start + start,
                    end=sentence.start + end,
                    label="typed_constraint",
                        typed_constraints=(GeographicEligibilityConstraint(
                            id="location", kind="geographic_eligibility",
                            locations=[item.strip() for item in re.split(r"\s+or\s+", place, flags=re.I)],
                            relation="any" if re.search(r"\bor\b", place, re.I) else "all",
                            source_text=sentence.text[start:end], confidence=0.88,
                        ),),
                )
            )

    for numeric in parse_numeric_thresholds(sentence.text, "constraint-source"):
        measure = _BANDWIDTH_MEASURE_RE.search(
            sentence.text,
            numeric.start,
            min(numeric.end, len(sentence.text)),
        )
        if measure is None:
            continue
        scope_start = max(0, min(numeric.start, measure.start()))
        domain = _BANDWIDTH_SOURCE_RE.search(
            sentence.text,
            scope_start,
            measure.start(),
        )
        start = domain.start() if domain is not None else measure.start()
        end = measure.end()
        trailing = re.match(
            r"\s*(?:(?:upload|download|upstream|downstream)\s+)?(?:speed|rate|bandwidth)\b",
            sentence.text[end : min(numeric.end, len(sentence.text))],
            re.I,
        )
        if trailing is not None:
            end += trailing.end()
        if end <= start:
            continue
        source_text = sentence.text[start:end].strip()
        domain_text = source_text.casefold()
        concept_name = "internet connection" if re.search(r"\b(?:internet|broadband)\b", domain_text) else "network bandwidth"
        components.append(
            _Component(
                concept=Concept(
                    name=concept_name,
                    canonical_id="constraint:numeric_threshold:network_bandwidth",
                    family="eligibility",
                    source_text=source_text,
                    confidence=0.90,
                ),
                start=sentence.start + start,
                end=sentence.start + end,
                label="typed_constraint",
                typed_constraints=(numeric.constraint,),
            )
        )
    return components


def _education_components(sentence: _Sentence, *, ignore_before: int = 0) -> list[_Component]:
    """Extract fields from degree and post-secondary education phrases."""

    text = sentence.text
    post_secondary = re.search(r"\bpost[- ]secondary\s+education\s+in\s+", text, re.I)
    if post_secondary is not None:
        region_start = post_secondary.end()
    else:
        degree = _DEGREE_RE.search(text)
        if degree is None:
            return []
        suffix = text[degree.end() :]
        field_intro = re.match(r"\s+(?:degree\s+)?in\s+", suffix, re.I)
        if field_intro is None:
            field_intro = re.match(
                r"\s+of\s+(?:arts|science|engineering|business\s+administration)\s+in\s+",
                suffix,
                re.I,
            )
        if field_intro is None:
            shared = re.search(r"\b(?:degree|diploma)\s+in\s+", suffix, re.I)
            credential_words = set(re.findall(r"\w+", suffix[:shared.start()].casefold())) if shared else set()
            if shared is None or not credential_words <= {
                'degree', 'master', 'masters', 'bachelor', 'bachelors', 'college',
                'cegep', 'diploma', 'associate', 'doctorate', 'doctoral', 'phd',
                's', 'or', 'and', 'a', 'an',
            }:
                return []
            field_intro = shared
        region_start = degree.end() + field_intro.end()

    equivalent = _EQUIVALENT_EXPERIENCE_RE.search(text, region_start)
    punctuation = re.search(r"[.!?;]", text[region_start:])
    region_end = equivalent.start() if equivalent is not None else (
        region_start + punctuation.start() if punctuation is not None else len(text)
    )
    region = text[region_start:region_end].rstrip(" \t,:;()")
    if not region:
        return []

    components: list[_Component] = []
    cursor = 0
    for part in re.split(r",|\bor\b", region, flags=re.I):
        local = region.casefold().find(part.casefold(), cursor)
        if local < 0:
            continue
        cursor = local + len(part)
        left = len(part) - len(part.lstrip(" \t,:;()"))
        right = len(part.rstrip(" \t,:;()"))
        value = part[left:right]
        article = re.match(r"(?:a|an)\s+", value, re.I)
        if article is not None:
            left += article.end()
            value = value[article.end() :]
        value = value.strip()
        if not value:
            continue
        start = sentence.start + region_start + local + left
        end = start + len(value)
        if start < sentence.start + ignore_before:
            continue
        components.append(_derived_component(sentence, value, "education", start, end, source_text=value))
    return components


def _experience_component(sentence: _Sentence, *, ignore_before: int = 0) -> _Component | None:
    duration = _DURATION_RE.search(sentence.text)
    if duration is None:
        return None
    phrase = re.search(r"\b(?:software\s+development|software)\s+experience\b", sentence.text, re.I)
    if phrase is None:
        return None
    if phrase.start() < ignore_before:
        return None
    return _derived_component(
        sentence,
        "software development experience" if "software development" in phrase.group(0).casefold() else "software experience",
        "experience",
        sentence.start + phrase.start(),
        sentence.start + phrase.end(),
        confidence=0.78,
    )


def _compound_behavior_components(sentence: _Sentence) -> list[_Component]:
    text = sentence.text
    components: list[_Component] = []
    work_style = re.search(
        r"\b(?P<independent>independently)\s+and\s+(?P<collaborative>collaboratively)\b",
        text,
        re.I,
    )
    if work_style:
        components.extend(
            [
                _derived_component(
                    sentence,
                    "independent work",
                    "behavioral",
                    sentence.start + work_style.start("independent"),
                    sentence.start + work_style.end("independent"),
                    confidence=0.78,
                ),
                _derived_component(
                    sentence,
                    "collaboration",
                    "behavioral",
                    sentence.start + work_style.start("collaborative"),
                    sentence.start + work_style.end("collaborative"),
                    confidence=0.78,
                ),
            ]
        )

    blocker = re.search(
        r"\b(?:communicate|share)\b[^.?!]*\b(?:questions?|blockers?|risks?|delays?)\b[^.?!]*\bearly\b",
        text,
        re.I,
    )
    if blocker:
        components.append(
            _derived_component(
                sentence,
                "proactive blocker communication",
                "behavioral",
                sentence.start + blocker.start(),
                sentence.start + blocker.end(),
                confidence=0.78,
                source_text=blocker.group(0),
            )
        )

    bring = re.search(r"\byou\s+bring\s+(?P<body>[^.?!]+)", text, re.I)
    if bring:
        body = bring.group("body")
        parts = [
            part
            for part in re.split(
                r",\s*(?=(?:a|an|the)\s)|,\s*and\s+|\band\s+(?=a|an|the)\s+",
                body,
            )
            if part.strip()
        ]
        cursor = 0
        for part in parts:
            value = part.strip(" ,")
            local = body.casefold().find(value.casefold(), cursor)
            if local < 0:
                continue
            cursor = local + len(value)
            components.append(
                _derived_component(
                    sentence,
                    value,
                    "behavioral",
                    sentence.start + bring.start("body") + local,
                    sentence.start + bring.start("body") + local + len(value),
                    confidence=0.62,
                    source_text=value,
                )
            )
    return components


def _components_for(sentence: _Sentence, spans: Sequence[_EntitySpan]) -> list[_Component]:
    role_preface = re.match(r"\s*as\s+(?:a|an)\s+[^,]{1,120},", sentence.text, re.I)
    ignore_before = role_preface.end() if role_preface else 0
    typed = [
        span
        for span in spans
        if span.label in _CONCEPT_LABELS
        and _overlaps(span, sentence)
        and span.start is not None
        and span.end is not None
        and max(span.start, sentence.start) >= sentence.start + ignore_before
    ]
    named = [
        *[item for item in _taxonomy_components(sentence.text, sentence.start) if item.start >= sentence.start + ignore_before],
        *_custom_components(sentence.text, sentence.start, ignore_before=ignore_before),
    ]
    components = [
        *_typed_constraint_components(sentence),
        *_action_components(sentence, ignore_before=ignore_before),
        *_pipeline_delivery_components(sentence, ignore_before=ignore_before),
        *_qualified_semantic_components(sentence, ignore_before=ignore_before),
        *_education_components(sentence, ignore_before=ignore_before),
        *_compound_behavior_components(sentence),
    ]
    if not components:
        # Preserve the existing semantic normalizers when they understand a
        # clause. Raw duty decomposition supplies structure for otherwise
        # uninterpreted text; it must not hide known concepts under an opaque
        # overlapping span and erase established matching coverage.
        for clause in _coordinated_action_components(sentence, ignore_before=ignore_before):
            known = [item for item in named if clause.start <= item.start and item.end <= clause.end]
            if known:
                components.extend(replace(item, clause_text=clause.concept.source_text) for item in known)
            else:
                components.append(clause)
    # Typed condition leaves own only their condition. Avoid a second broad
    # model/taxonomy/action node duplicating the same text and score weight.
    typed_conditions = [item for item in components if item.label == "typed_constraint"]
    components = [item for item in components if item.label == "typed_constraint" or not any(
        max(item.start, condition.start) < min(item.end, condition.end) for condition in typed_conditions
    )]
    experience = _experience_component(sentence, ignore_before=ignore_before)
    if experience is not None:
        components.append(experience)
    for span in typed:
        local_start = max(span.start or sentence.start, sentence.start)
        local_end = min(span.end or sentence.end, sentence.end)
        raw_text = sentence.text[local_start - sentence.start : local_end - sentence.start]
        # A model sometimes labels a paragraph rather than a concept. Named
        # components below remain usable; otherwise preserve an uncertain
        # source-backed label instead of violating the concept contract.
        if len(raw_text) > 300:
            continue
        nested_matches = [item for item in named if local_start <= item.start and item.end <= local_end]
        if len(nested_matches) > 1 or (local_end - local_start) / max(1, sentence.end - sentence.start) > 0.72 and named:
            continue
        if any(local_start < item.end and local_end > item.start for item in components):
            continue
        canonical = ALIAS_TO_CANONICAL.get(_normalize(raw_text))
        if canonical in {"c", "r", "go"} and not find_skill(sentence.text, canonical):
            canonical = None
        if canonical and canonical in TAXONOMY:
            name = canonical
            family = TAXONOMY[canonical][0]
        else:
            name = raw_text.strip()
            family = {
                "hard_skill": "technical_skill",
                "experience_requirement": "experience",
                "education_requirement": "education",
                "certification_requirement": "certification",
                "responsibility": "responsibility",
                "quantitative_constraint": "experience",
                "domain_knowledge": "other",
            }.get(span.label, "other")
        if any(_normalize(item.concept.name) == _normalize(name) for item in components):
            continue
        components.append(
            _Component(
                concept=Concept(
                    name=name,
                    canonical_id=canonical,
                    family=family,
                    source_text=raw_text,
                    confidence=max(0.0, min(1.0, span.confidence)),
                ),
                start=local_start,
                end=local_end,
                label=span.label,
            )
        )
    for item in named:
        if not any(
            _normalize(existing.concept.name) == _normalize(item.concept.name)
            or item.start < existing.end and item.end > existing.start
            for existing in components
        ):
            components.append(item)
    degree = _DEGREE_RE.search(sentence.text)
    if degree and not any(item.concept.family == "education" for item in components):
        components.append(
            _Component(
                concept=Concept(
                    name="education degree",
                    canonical_id="scanner:education_degree",
                    family="education",
                    source_text=degree.group(0),
                    confidence=0.76,
                ),
                start=sentence.start + degree.start(),
                end=sentence.start + degree.end(),
                label="derived_degree",
            )
        )
    components.sort(key=lambda item: (item.start, item.end, item.concept.name.casefold()))
    if not components:
        action = _direct_action_clause(sentence.text)
        if action is not None:
            start = action.start()
            end = len(sentence.text.rstrip(" \t,;:"))
            phrase = sentence.text[start:end].strip()
            if phrase and len(phrase) <= 300:
                components.append(
                    _Component(
                        concept=Concept(
                            name=phrase,
                            canonical_id=f"scanner:duty_{_normalize(phrase).replace(' ', '_')}"[:200],
                            family="responsibility",
                            source_text=phrase,
                            confidence=0.68,
                        ),
                        start=sentence.start + start,
                        end=sentence.start + end,
                        label="coordinated_action",
                    )
                )
    if not components:
        family = (
            "eligibility"
            if _ELIGIBILITY_RE.search(sentence.text)
            else "behavioral"
            if re.search(r"\b(?:communication|collaboration|curiosity|interest|emotional\s+intelligence|learn|learning)\b", sentence.text, re.I)
            else "other"
        )
        fallback_start = min(ignore_before, max(0, len(sentence.text) - 1))
        fallback_text = sentence.text[fallback_start:].strip() or sentence.text
        components.append(
            _Component(
                concept=Concept(
                    name=fallback_text[:300],
                    family=family,
                    source_text=fallback_text[:2_000],
                    confidence=0.25,
                ),
                start=sentence.start + fallback_start,
                end=sentence.end,
                label="derived_source_phrase",
            )
        )
    return components


def _without_including_umbrella(
    sentence: _Sentence,
    components: Sequence[_Component],
) -> list[_Component]:
    """Drop the final pre-list concept when ``including`` introduces its members.

    The noun phrase immediately before an ``including`` list is an umbrella,
    not a sibling obligation. Restrict removal to the rightmost coordinated
    phrase so an earlier independent concept (for example, Python in
    "Python and cloud technologies, including AWS") remains required.
    """

    marker = _INCLUDING_LIST_RE.search(sentence.text)
    if marker is None:
        return list(components)

    absolute_marker_end = sentence.start + marker.end()
    if not any(component.start >= absolute_marker_end for component in components):
        return list(components)

    prefix = sentence.text[: marker.start()]
    content_end = len(prefix.rstrip(" \t\r\n,;:"))
    if content_end == 0:
        return list(components)
    prefix = prefix[:content_end]

    boundaries = list(re.finditer(r",|;|:|\b(?:and|or)\b", prefix, re.I))
    phrase_start = boundaries[-1].end() if boundaries else 0
    phrase_start += len(prefix[phrase_start:]) - len(prefix[phrase_start:].lstrip())
    phrase_start_absolute = sentence.start + phrase_start
    phrase_end_absolute = sentence.start + content_end

    umbrella_components = [
        component
        for component in components
        if component.start >= phrase_start_absolute
        and component.end <= phrase_end_absolute
    ]
    if not umbrella_components:
        return list(components)

    # Only remove components belonging to the trailing umbrella phrase. This
    # also handles nested model spans such as both "cloud" and "cloud
    # technologies" without relying on a fixed list of umbrella nouns.
    return [component for component in components if component not in umbrella_components]


def _scope_trailing_domains(
    sentence: _Sentence,
    components: Sequence[_Component],
) -> list[_Component]:
    """Attach a domain list to its abstract focus instead of scoring each domain.

    In phrases such as "curiosity about industry trends in technology and
    software development", the coordinated tail qualifies the focus
    ("industry trends"). It does not create independent curiosity obligations.
    Ordinary coordinated skill lists do not match this abstract-focus pattern.
    """

    for match in _SCOPED_DOMAIN_RE.finditer(sentence.text):
        head_text = match.group("head")
        head_start_in_sentence = match.start("head")
        has_expectation_signal = any(
            pattern.search(sentence.text[:head_start_in_sentence])
            for pattern, _kind, _confidence in _EXPECTATION_CUES
        )
        if not has_expectation_signal:
            continue
        head_start = sentence.start + match.start("head")
        head_end = sentence.start + match.end("head")
        scope_start = sentence.start + match.start("scope")
        scope_end = sentence.start + match.end("scope")
        crossing_scope = [
            component
            for component in components
            if component.start < scope_start and component.end > scope_start
        ]
        usable_components = [component for component in components if component not in crossing_scope]
        focus = next(
            (
                component
                for component in usable_components
                if component.start < head_end and component.end > head_start
            ),
            None,
        )
        if focus is None:
            cue_kinds = {
                kind
                for pattern, kind, _confidence in _EXPECTATION_CUES
                if pattern.search(sentence.text[:head_start_in_sentence])
            }
            family = (
                "behavioral"
                if cue_kinds.intersection(
                    {
                        ExpectationKind.CURIOSITY,
                        ExpectationKind.DEVELOPMENTAL_INTEREST,
                        ExpectationKind.INTEREST,
                        ExpectationKind.WILLINGNESS_TO_LEARN,
                    }
                )
                else "other"
            )
            normalized_head = _normalize(head_text).replace(" ", "_")
            focus = _Component(
                concept=Concept(
                    name=head_text,
                    canonical_id=f"scanner:scoped_focus_{normalized_head}"[:200],
                    family=family,
                    source_text=head_text,
                    confidence=0.58,
                ),
                start=head_start,
                end=head_end,
                label="derived_scoped_focus",
            )
            usable_components = [*usable_components, focus]
        scoped_components = [
            component
            for component in usable_components
            if component.start >= scope_start and component.end <= scope_end
        ]
        scope_text = match.group("scope").strip(" \t,;:")[:500]
        if not scope_text:
            continue
        scoped_focus = replace(focus, scope=scope_text)
        return [
            scoped_focus if component is focus else component
            for component in usable_components
            if component not in scoped_components
        ]
    return list(components)


def _expectation_for(sentence: _Sentence, component: _Component) -> Expectation:
    if component.clause_text is not None:
        interpreted = _expectation_for(sentence, replace(component, clause_text=None))
        return interpreted.model_copy(update={
            "qualifier": component.clause_text[:500], "source_text": component.clause_text[:2_000],
        })
    if component.concept.family == "education":
        return Expectation(
            kind=ExpectationKind.KNOWLEDGE,
            qualifier=component.concept.source_text or component.concept.name,
            source_text=component.concept.source_text or component.concept.name,
            confidence=0.86,
        )
    if component.label == "typed_constraint":
        clause = component.concept.source_text or component.concept.name
        return Expectation(
            kind=ExpectationKind.OTHER,
            qualifier=clause[:500],
            source_text=clause[:2_000],
            confidence=0.90,
        )
    if component.label == "coordinated_action":
        clause = component.concept.source_text or component.concept.name
        return Expectation(
            kind=ExpectationKind.ABILITY_TO_PERFORM,
            qualifier=clause[:500],
            source_text=clause[:2_000],
            confidence=0.82,
        )
    relative_start = max(0, component.start - sentence.start)
    cues: list[tuple[int, int, ExpectationKind, float, str]] = []
    for pattern, kind, confidence in _EXPECTATION_CUES:
        for match in pattern.finditer(sentence.text):
            cues.append((match.start(), match.end(), kind, confidence, match.group(0)))
    if component.concept.name in {
        "software development lifecycle",
        "requirements translation",
        "technical execution",
        "data-driven decision making",
        "communication",
        "ownership",
        "system scalability",
        "distributed systems",
        "product outcomes",
        "code quality",
        "deadline adherence",
        "resource allocation",
        "pipeline design",
        "pipeline development",
        "pipeline deployment",
    }:
        cue = (
            min(cues, key=lambda item: min(abs(relative_start - item[0]), abs(relative_start - item[1])))
            if cues
            else None
        )
        return Expectation(
            kind=cue[2] if cue else ExpectationKind.ABILITY_TO_PERFORM,
            qualifier=sentence.text[:500],
            source_text=(cue[4] if cue else sentence.text)[:2_000],
            confidence=cue[3] if cue else 0.58,
        )
    if cues:
        cue = min(cues, key=lambda item: min(abs(relative_start - item[0]), abs(relative_start - item[1])))
        # The cue identifies the expectation, not its complete scope. A small
        # character window can drop "support" from support documentation or
        # a named domain from the requirement. Preserve the source clause.
        qualifier = sentence.text.strip()
        return Expectation(kind=cue[2], qualifier=qualifier[:500], source_text=cue[4], confidence=cue[3])
    if component.concept.family == "responsibility":
        return Expectation(
            kind=ExpectationKind.ABILITY_TO_PERFORM,
            qualifier=sentence.text[:500],
            source_text=sentence.text[:2_000],
            confidence=0.58,
        )
    return Expectation(kind=ExpectationKind.OTHER, source_text=sentence.text[:2_000], confidence=0.35)


def _expectations_for(sentence: _Sentence, component: _Component) -> list[Expectation]:
    """Keep distinct expectations when one concept has multiple predicates."""

    interest = re.search(r"\bdemonstrated\s+interest\s+in\s+(?P<concept>[^,.;]+)", sentence.text, re.I)
    integration = re.search(
        r"\b(?P<application>(?:with\s+)?(?:a\s+)?(?:proactive|active)\s+mindset\b.{0,100}"
        r"\bintegrat(?:e|ing)\b.{0,100}\b(?:day[- ]to[- ]day|daily)\s+work\b[^.;]*)",
        sentence.text,
        re.I,
    )
    component_start = component.start - sentence.start
    if (
        interest
        and integration
        and interest.start("concept") <= component_start <= interest.end("concept")
    ):
        interest_text = interest.group(0).strip()
        application_text = integration.group("application").strip(" ,")
        return [
            Expectation(
                kind=ExpectationKind.INTEREST,
                qualifier=interest_text,
                source_text="demonstrated interest",
                confidence=0.90,
            ),
            Expectation(
                kind=ExpectationKind.DEMONSTRATED_APPLICATION,
                qualifier=application_text,
                source_text=application_text[:200],
                confidence=0.88,
            ),
        ]
    return [_expectation_for(sentence, component)]


def _contextual_modifiers_for(sentence: _Sentence) -> list[RequirementContextualModifier]:
    modifiers: list[RequirementContextualModifier] = []
    for kind, pattern, confidence in _CONTEXTUAL_MODIFIER_PATTERNS:
        for match in pattern.finditer(sentence.text):
            modifiers.append(
                RequirementContextualModifier(
                    kind=kind,
                    source_text=match.group(0),
                    confidence=confidence,
                )
            )
    return modifiers


def _constraint_for(sentence: _Sentence, component: _Component, node_id: str) -> list[Any]:
    if component.typed_constraints:
        return [item.model_copy(update={"id": f"{node_id}-constraint-{index}"})
                for index, item in enumerate(component.typed_constraints, 1)]
    constraints: list[Any] = []
    years = _YEAR_RE.search(sentence.text)
    if years and component.concept.family in {"hard_skill", "technical_skill", "experience", "responsibility", "other"}:
        def number_value(value: str) -> float:
            return _NUMBER_WORDS.get(value.casefold(), float(value) if re.fullmatch(r"\d+(?:\.\d+)?", value) else 0.0)

        raw_years = years.group("minimum").casefold()
        minimum = number_value(raw_years)
        raw_maximum = years.group("maximum")
        maximum = number_value(raw_maximum) if raw_maximum else None
        qualifier = (years.group("qualifier") or "").casefold()
        source_text = sentence.text[years.start() : years.end()].strip()
        is_approximate = bool(years.group("approx"))
        is_range = maximum is not None
        is_upper_bound = qualifier in {"up to", "less than", "fewer than"}
        if is_range or is_approximate or is_upper_bound:
            duration_minimum = None if is_upper_bound else minimum
            duration_maximum = maximum if maximum is not None else minimum if is_approximate or is_upper_bound else None
            allowed_sources = parse_duration_allowed_sources(sentence.text)
            constraints.append(
                ExperienceDurationConstraint(
                    id=f"{node_id}-duration",
                    kind="experience_duration",
                    min_years=duration_minimum,
                    max_years=duration_maximum,
                    min_operator="gte",
                    max_operator="lte" if is_range or is_approximate or qualifier == "up to" else "lt",
                    approximate=is_approximate,
                    allowed_evidence_sources=allowed_sources,
                    source_text=source_text,
                    confidence=0.90,
                )
            )
        else:
            constraints.append(
                MinimumYearsConstraint(
                    id=f"{node_id}-years",
                    kind="minimum_years",
                    years=minimum,
                    operator="gt" if qualifier in {"more than", "over"} else "gte",
                    source_text=source_text,
                    confidence=0.90,
                )
            )
    degree = _DEGREE_RE.search(sentence.text)
    if degree and component.concept.family == "education":
        levels = []
        credential_region = re.split(r"\bin\b", sentence.text, maxsplit=1, flags=re.I)[0]
        credentials = list(_DEGREE_RE.finditer(credential_region)) or [degree]
        for credential in credentials:
            raw_degree = credential.group("degree").casefold().replace("’", "'").replace(".", "")
            levels.append("doctorate" if "ph" in raw_degree or "doctor" in raw_degree else "master" if any(word in raw_degree for word in ("master", "msc", "ms", "mba")) else "bachelor" if any(word in raw_degree for word in ("bachelor", "bsc", "bs", "ba", "undergraduate", "university")) else "high school" if "high school" in raw_degree else "associate")
        level = (
            min(levels, key=lambda value: ['high school', 'associate', 'bachelor', 'master', 'doctorate'].index(value))
            if len(levels) > 1 and re.search(r"\bor\b", credential_region, re.I)
            else levels[0]
        )
        # A model may label the entire credential instead of a discipline.
        # "Undergraduate degree or equivalent" is a level, not a study field.
        name = component.concept.name
        discipline = _DEGREE_RE.sub("", name)
        discipline = re.sub(
            r"\b(?:education|degree|diploma|credential|qualification|equivalent|"
            r"high|school|or|and|an?|the|in|of)\b", "", discipline, flags=re.I,
        )
        has_discipline = bool(re.search(r"\w", discipline))
        constraints.append(
            DegreeConstraint(
                id=f"{node_id}-degree",
                kind="degree",
                level=level,
                field_of_study=(
                    name if has_discipline else None
                ),
                source_text=degree.group(0),
                confidence=0.90,
            )
        )
    if component.concept.family == "certification":
        constraints.append(
            CertificationConstraint(
                id=f"{node_id}-certification",
                kind="certification",
                name=component.concept.name,
                source_text=component.concept.source_text or component.concept.name,
                confidence=component.concept.confidence,
            )
        )
    if component.concept.name.casefold() in _LANGUAGE_NAMES and _LANGUAGE_RE.search(sentence.text):
        language_cue = _LANGUAGE_RE.search(sentence.text)
        constraints.append(
            LanguageProficiencyConstraint(
                id=f"{node_id}-language",
                kind="language_proficiency",
                language=component.concept.name,
                level=language_cue.group(0).casefold() if language_cue else None,
                source_text=language_cue.group(0) if language_cue else sentence.text,
                confidence=0.88,
            )
        )
    if component.concept.canonical_id == "constraint:work_authorization":
        authorization = parse_work_authorization(sentence.text, f"{node_id}-authorization")
        if authorization is not None:
            constraints.append(authorization)
    location = _LOCATION_REQUIREMENT_RE.search(sentence.text)
    if component.concept.canonical_id == "constraint:geographic_eligibility" and location:
        raw_locations = location.group("place").strip(" ,;:")
        relation = "any" if re.search(r"\bor\b", raw_locations, re.I) else "all"
        locations = [
            re.sub(r"^(?:the|a|an)\s+", "", item.strip(), flags=re.I)
            for item in re.split(r"\s+or\s+", raw_locations, flags=re.I)
            if item.strip()
        ]
        constraints.append(
            GeographicEligibilityConstraint(
                id=f"{node_id}-location",
                kind="geographic_eligibility",
                locations=locations or [raw_locations],
                relation=relation,
                source_text=sentence.text[location.start() : location.end()],
                confidence=0.84,
            )
        )
    return constraints


def _importance(sentence: _Sentence, spans: Sequence[_EntitySpan]) -> tuple[RequirementImportance, float, list[ImportanceEvidence]]:
    text = sentence.text
    evidence: list[ImportanceEvidence] = []
    negated = _NEGATED_REQUIRED_RE.search(text)
    required = _REQUIRED_RE.search(text)
    preferred = _PREFERRED_RE.search(text)
    model_preferred = [span for span in spans if span.label == "preferred_requirement" and _overlaps(span, sentence)]

    if negated:
        evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.NEGATED, interpretation=RequirementImportance.UNKNOWN, source_text=negated.group(0), confidence=0.92))
        return RequirementImportance.UNKNOWN, 0.92, evidence
    if (preferred or model_preferred) and required:
        evidence.extend(
            [
                ImportanceEvidence(
                    kind=ImportanceEvidenceKind.EXPLICIT_PREFERRED if preferred else ImportanceEvidenceKind.MODEL_LABEL,
                    interpretation=RequirementImportance.PREFERRED,
                    source_text=(preferred.group(0) if preferred else model_preferred[0].text)[:500],
                    confidence=0.88 if preferred else model_preferred[0].confidence,
                ),
                ImportanceEvidence(kind=ImportanceEvidenceKind.EXPLICIT_REQUIRED, interpretation=RequirementImportance.REQUIRED, source_text=required.group(0), confidence=0.88),
            ]
        )
        return RequirementImportance.UNKNOWN, 0.70, evidence
    if preferred or model_preferred:
        source_text = preferred.group(0) if preferred else model_preferred[0].text
        evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.EXPLICIT_PREFERRED if preferred else ImportanceEvidenceKind.MODEL_LABEL, interpretation=RequirementImportance.PREFERRED, source_text=source_text[:500], confidence=0.94 if preferred else model_preferred[0].confidence))
        return RequirementImportance.PREFERRED, evidence[-1].confidence, evidence
    if required:
        evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.EXPLICIT_REQUIRED, interpretation=RequirementImportance.REQUIRED, source_text=required.group(0), confidence=0.94))
        return RequirementImportance.REQUIRED, 0.94, evidence
    if sentence.section.purpose is SectionPurpose.CANDIDATE_PREFERENCES:
        evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.SECTION_CONTEXT, interpretation=RequirementImportance.PREFERRED, source_text=sentence.section.title or "preferred section", confidence=sentence.section.confidence))
        return RequirementImportance.PREFERRED, sentence.section.confidence, evidence
    if sentence.section.purpose is SectionPurpose.CANDIDATE_EXPECTATIONS:
        evidence.append(
            ImportanceEvidence(
                kind=ImportanceEvidenceKind.SECTION_CONTEXT,
                interpretation=RequirementImportance.UNKNOWN,
                source_text=sentence.section.title or "candidate expectation",
                confidence=sentence.section.confidence,
            )
        )
        return RequirementImportance.UNKNOWN, sentence.section.confidence, evidence
    if _CANDIDATE_EXPECTATION_RE.search(text):
        evidence.append(
            ImportanceEvidence(
                kind=ImportanceEvidenceKind.SENTENCE_CLASSIFIER,
                interpretation=RequirementImportance.UNKNOWN,
                source_text=_CANDIDATE_EXPECTATION_RE.search(text).group(0),
                confidence=0.78,
            )
        )
        return RequirementImportance.UNKNOWN, 0.78, evidence
    if sentence.section.purpose in {
        SectionPurpose.CANDIDATE_RESPONSIBILITIES,
        SectionPurpose.CANDIDATE_QUALIFICATIONS,
        SectionPurpose.CANDIDATE_EXPECTATIONS,
    }:
        if sentence.section.confidence < 0.70:
            evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.SECTION_CONTEXT, interpretation=RequirementImportance.UNKNOWN, source_text=sentence.section.title or "low-confidence candidate-facing section", confidence=sentence.section.confidence))
            return RequirementImportance.UNKNOWN, sentence.section.confidence, evidence
        evidence.append(ImportanceEvidence(kind=ImportanceEvidenceKind.SECTION_CONTEXT, interpretation=RequirementImportance.REQUIRED, source_text=sentence.section.title or "candidate-facing section", confidence=sentence.section.confidence))
        return RequirementImportance.REQUIRED, sentence.section.confidence * 0.70, evidence
    return RequirementImportance.UNKNOWN, 0.45, evidence


def _relation_tree(
    sentence: _Sentence,
    components: Sequence[_Component],
    component_nodes: Sequence[ExpressionNode],
    requirement_id: str,
    confidence: float,
) -> ExpressionNode:
    if len(component_nodes) == 1:
        return component_nodes[0]
    explicit_one_of = bool(re.search(r"\b(?:at\s+least\s+one|one\s+of|either)\b", sentence.text, re.I))
    has_example_marker = _example_marker(sentence.text) is not None
    if explicit_one_of:
        return AnyExpression(
            kind="any",
            id=f"{requirement_id}-any",
            children=list(component_nodes),
            modifiers=ExpressionModifiers(list_semantics="examples" if has_example_marker else "unknown"),
            confidence=confidence,
        )

    gaps: list[str] = []
    for left, right in zip(components, components[1:], strict=False):
        gap = sentence.text[left.end - sentence.start : right.start - sentence.start]
        # The alternative in "visualization tools or libraries to communicate"
        # qualifies the means; communication is a purpose, not an alternative
        # that can bypass the tools obligation.
        gap = re.sub(r"\bor\b(?=\s+(?:tools?|libraries|frameworks?|platforms?)\s+(?:to|for)\s*$)", 'and', gap, flags=re.I)
        gaps.append(gap)
    explicit_or = any(re.search(r"\bor\b", gap, re.I) for gap in gaps)
    explicit_and = any(re.search(r"\band\b", gap, re.I) for gap in gaps)

    connectors: list[str] = []
    for gap in gaps:
        if re.search(r"\bor\b|/", gap, re.I):
            connectors.append("or")
        elif re.search(r"\band\b", gap, re.I):
            connectors.append("and")
        elif explicit_or and not explicit_and:
            connectors.append("or")
        elif explicit_or and re.search(r",", gap):
            connectors.append("or")
        else:
            connectors.append("and")

    comma_and_group = explicit_or and any(re.search(r",\s*and\b", gap, re.I) for gap in gaps)
    tokens: list[ExpressionNode | str] = [
        *(["("] if comma_and_group else []),
        component_nodes[0],
    ]
    for gap, connector, node in zip(gaps, connectors, component_nodes[1:], strict=True):
        if comma_and_group and re.search(r",\s*and\b", gap, re.I):
            tokens.append(")")
        tokens.extend(")" for _ in re.finditer(r"\)", gap))
        tokens.append(connector)
        tokens.extend("(" for _ in re.finditer(r"\(", gap))
        tokens.append(node)
    tokens.extend(")" for _ in re.finditer(r"\)", sentence.text[components[-1].end - sentence.start :]))

    # Parentheses in a source list may be attached to the first component.
    prefix = sentence.text[: components[0].start - sentence.start]
    opening = len(re.findall(r"\(", prefix)) - len(re.findall(r"\)", prefix))
    if opening > 0:
        tokens = [*("(" for _ in range(opening)), *tokens]

    position = 0

    def combine(kind: str, children: list[ExpressionNode], suffix: str) -> ExpressionNode:
        flattened: list[ExpressionNode] = []
        for child in children:
            if kind == "any" and isinstance(child, AnyExpression):
                flattened.extend(child.children)
            elif kind == "all" and isinstance(child, AllExpression):
                flattened.extend(child.children)
            else:
                flattened.append(child)
        expression_modifiers = ExpressionModifiers(
            list_semantics="examples" if has_example_marker else "unknown"
        )
        if kind == "any":
            return AnyExpression(
                kind="any",
                id=f"{requirement_id}-any{suffix}",
                children=flattened,
                modifiers=expression_modifiers,
                confidence=confidence,
            )
        return AllExpression(
            kind="all",
            id=f"{requirement_id}-all{suffix}",
            children=flattened,
            modifiers=expression_modifiers,
            confidence=confidence,
        )

    def parse_primary() -> ExpressionNode:
        nonlocal position
        if position < len(tokens) and tokens[position] == "(":
            position += 1
            value = parse_or()
            if position < len(tokens) and tokens[position] == ")":
                position += 1
            return value
        value = tokens[position]
        position += 1
        if isinstance(value, str):
            raise ValueError("logical expression parser expected a component")
        return value

    def parse_and() -> ExpressionNode:
        nonlocal position
        values = [parse_primary()]
        while position < len(tokens) and tokens[position] == "and":
            position += 1
            values.append(parse_primary())
        return values[0] if len(values) == 1 else combine("all", values, f"-{position}")

    def parse_or() -> ExpressionNode:
        nonlocal position
        values = [parse_and()]
        while position < len(tokens) and tokens[position] == "or":
            position += 1
            values.append(parse_and())
        return values[0] if len(values) == 1 else combine("any", values, f"-{position}")

    try:
        expression = parse_or()
    except (IndexError, ValueError):
        return AllExpression(
            kind="all",
            id=f"{requirement_id}-all",
            children=list(component_nodes),
            modifiers=ExpressionModifiers(list_semantics="unknown"),
            confidence=confidence,
        )
    if position != len(tokens):
        return AllExpression(
            kind="all",
            id=f"{requirement_id}-all",
            children=list(component_nodes),
            modifiers=ExpressionModifiers(list_semantics="unknown"),
            confidence=confidence,
        )
    return expression


def _requirement_family(sentence: _Sentence, components: Sequence[_Component]) -> RequirementFamily:
    if re.search(r"\b(?:bilingual|language proficiency|fluent in)\b", sentence.text, re.I):
        return RequirementFamily.LANGUAGE
    if re.search(r"\b(?:authorized to work|work authorization|eligible to work|must reside|must be located|must be based in)\b", sentence.text, re.I):
        return RequirementFamily.ELIGIBILITY
    if _YEAR_RE.search(sentence.text):
        return RequirementFamily.EXPERIENCE
    if _DEGREE_RE.search(sentence.text):
        return RequirementFamily.EDUCATION
    families = {item.concept.family for item in components}
    if "certification" in families:
        return RequirementFamily.CERTIFICATION
    if "education" in families:
        return RequirementFamily.EDUCATION
    if "experience" in families:
        return RequirementFamily.EXPERIENCE
    if (
        "responsibility" in families
        and sentence.section.purpose is SectionPurpose.CANDIDATE_RESPONSIBILITIES
    ):
        return RequirementFamily.RESPONSIBILITY
    if "technical_skill" in families or "hard_skill" in families:
        return RequirementFamily.TECHNICAL_SKILL
    if "behavioral" in families or any(word in sentence.text.casefold() for word in ("communication", "collaborat", "curiosity", "interest")):
        return RequirementFamily.BEHAVIORAL
    if sentence.section.purpose is SectionPurpose.CANDIDATE_RESPONSIBILITIES:
        return RequirementFamily.RESPONSIBILITY
    if "responsibility" in families:
        return RequirementFamily.RESPONSIBILITY
    return RequirementFamily.OTHER


def _component_node(
    sentence: _Sentence,
    component: _Component,
    requirement_id: str,
    component_index: int,
    confidence: float,
    *,
    is_example: bool = False,
) -> ExpressionNode:
    node_id = f"{requirement_id}-component-{component_index:02d}"
    local_start = max(0, component.start - sentence.start)
    local_end = min(len(sentence.text), component.end - sentence.start)
    local_text = sentence.text[max(0, local_start - 32) : min(len(sentence.text), local_end + 48)]
    optional = is_example or bool(re.search(r"\b(?:optional(?:ly)?|optionally)\b", local_text, re.I))
    expectations = _expectations_for(sentence, component)
    leaves = [
        RequirementLeaf(
            kind="leaf",
            id=node_id if len(expectations) == 1 else f"{node_id}-expectation-{expectation_index:02d}",
            concept=component.concept,
            expectation=expectation,
            source_start=component.start,
            source_end=component.end,
            constraints=(
                _constraint_for(sentence, component, node_id)
                if expectation_index == 1
                else []
            ),
            modifiers=ExpressionModifiers(
                optional=optional,
                list_semantics="examples" if is_example else "unknown",
                scope=component.scope,
            ),
            confidence=min(confidence, component.concept.confidence),
        )
        for expectation_index, expectation in enumerate(expectations, start=1)
    ]
    if len(leaves) == 1:
        return leaves[0]
    return AllExpression(
        kind="all",
        id=f"{node_id}-expectations",
        children=leaves,
        confidence=min(confidence, component.concept.confidence),
    )


def _example_subject_component(
    sentence: _Sentence,
    marker: re.Match[str],
    examples: Sequence[_Component],
) -> _Component | None:
    marker_start = _example_marker_start(marker)
    cue_ends = [
        match.end()
        for pattern, _kind, _confidence in _EXPECTATION_CUES
        for match in pattern.finditer(sentence.text)
        if match.end() <= marker_start
    ]
    phrase_start = max(cue_ends, default=0)
    leading = re.compile(
        r"^\s*(?:(?:at\s+least\s+one|one\s+of)|(?:with|in|of|for|about|to|the|a|an))\b[\s,:-]*",
        re.I,
    )
    raw_phrase = sentence.text[phrase_start:marker_start]
    while prefix := leading.match(raw_phrase):
        phrase_start += prefix.end()
        raw_phrase = sentence.text[phrase_start:marker_start]
    phrase = raw_phrase.strip(" ,:;()")
    if not phrase:
        return None
    phrase_start += len(raw_phrase) - len(raw_phrase.lstrip(" ,:;()"))
    phrase = phrase[:200].strip()
    if not phrase:
        return None

    families = {item.concept.family for item in examples}
    family = next(iter(families)) if len(families) == 1 else "other"
    normalized = _normalize(phrase).replace(" ", "_")
    return _Component(
        concept=Concept(
            name=phrase,
            canonical_id=f"scanner:umbrella_{normalized}"[:200],
            family=family,
            source_text=phrase,
            confidence=min(0.65, max(0.45, sum(item.concept.confidence for item in examples) / len(examples))),
        ),
        start=sentence.start + phrase_start,
        end=sentence.start + phrase_start + len(phrase),
        label="derived_example_umbrella",
    )


def _examples_expression(
    sentence: _Sentence,
    components: Sequence[_Component],
    requirement_id: str,
    confidence: float,
) -> tuple[ExpressionNode, list[_Component]] | None:
    marker = _example_marker(sentence.text)
    if marker is None or re.search(r"\b(?:at\s+least\s+one|one\s+of|either)\b", sentence.text, re.I):
        return None
    # A conjunction outside a closed parenthetical example list belongs to
    # the requirement, not to its illustrative members: tools (e.g. Jira)
    # OR Agile is satisfied by either branch.
    opening = sentence.text.rfind('(', 0, _example_marker_start(marker))
    if opening >= 0:
        depth = 1
        closing = None
        for offset in range(opening + 1, len(sentence.text)):
            depth += (sentence.text[offset] == '(') - (sentence.text[offset] == ')')
            if depth == 0:
                closing = offset
                break
        tail = re.match(r'\s*,?\s*(or|and)\b', sentence.text[closing + 1:], re.I) if closing is not None else None
        if tail:
            left_components = [item for item in components if item.end <= sentence.start + closing + 1]
            right_components = [item for item in components if item.start >= sentence.start + closing + 1 + tail.end()]
            left_sentence = replace(sentence, text=sentence.text[:closing + 1], end=sentence.start + closing + 1)
            left_result = _examples_expression(left_sentence, left_components, requirement_id + '-scope', confidence)
            if left_result is not None and right_components:
                right_nodes = [_component_node(sentence, item, requirement_id + '-tail', index, confidence)
                               for index, item in enumerate(right_components, start=1)]
                right = _relation_tree(sentence, right_components, right_nodes, requirement_id + '-tail', confidence)
                expression_type = AnyExpression if tail.group(1).casefold() == 'or' else AllExpression
                return expression_type(
                    kind='any' if expression_type is AnyExpression else 'all',
                    id=requirement_id + '-parenthetical-scope',
                    children=[left_result[0], right], confidence=confidence,
                ), [*left_result[1], *right_components]
    marker_start = sentence.start + _example_marker_start(marker)
    marker_end = sentence.start + _example_marker_end(marker)
    example_components = [item for item in components if item.start >= marker_end]
    if not example_components:
        return None
    subject_component = _example_subject_component(sentence, marker, example_components)
    if subject_component is None:
        return None
    subject_candidates = [
        item
        for item in components
        if item.end <= marker_start
        and item.start >= subject_component.start
        and not any(item.start < example.end and item.end > example.start for example in example_components)
    ]
    if subject_candidates:
        # Keep an independent concept before a trailing umbrella separate:
        # ``Python and cloud technologies, including AWS`` means Python AND
        # the cloud-technologies obligation, not one opaque umbrella phrase.
        subject_component = max(subject_candidates, key=lambda item: (item.end, item.start))

    leading_components = [
        item
        for item in components
        if item.end <= marker_start
        and not (
            item.start < subject_component.end
            and item.end > subject_component.start
        )
    ]
    next_index = len(leading_components) + 1
    subject_node = _component_node(sentence, subject_component, requirement_id, next_index, confidence)
    nested_groups: dict[int, list[_Component]] = {}
    for nested_marker in _EXAMPLE_LIST_RE.finditer(sentence.text):
        if nested_marker.start() < _example_marker_end(marker):
            continue
        opening = sentence.text.rfind("(", _example_marker_end(marker), nested_marker.start())
        closing = sentence.text.find(")", nested_marker.end())
        if opening < 0 or closing < 0:
            continue
        parent_candidates = [
            item
            for item in example_components
            if item.start >= marker_end and item.end <= sentence.start + opening
        ]
        nested_children = [
            item
            for item in example_components
            if item.start >= sentence.start + nested_marker.end()
            and item.end <= sentence.start + closing
        ]
        if parent_candidates and nested_children:
            parent = max(parent_candidates, key=lambda item: (item.end, item.start))
            nested_groups[id(parent)] = nested_children

    nested_children = {id(child) for children in nested_groups.values() for child in children}
    example_nodes: list[ExpressionNode] = []
    node_index = next_index
    for item in example_components:
        if id(item) in nested_children:
            continue
        node_index += 1
        item_node = _component_node(
            sentence,
            item,
            requirement_id,
            node_index,
            confidence,
            is_example=True,
        )
        children = nested_groups.get(id(item))
        if children:
            nested_nodes: list[ExpressionNode] = []
            for child in children:
                node_index += 1
                nested_nodes.append(
                    _component_node(
                        sentence,
                        child,
                        requirement_id,
                        node_index,
                        confidence,
                        is_example=True,
                    )
                )
            example_nodes.append(
                ExamplesExpression(
                    kind="examples",
                    id=f"{requirement_id}-nested-examples-{node_index}",
                    subject=item_node,
                    examples=nested_nodes,
                    min_supporting_examples=1,
                    modifiers=ExpressionModifiers(list_semantics="examples"),
                    confidence=confidence,
                )
            )
        else:
            example_nodes.append(item_node)
    examples_expression = ExamplesExpression(
        kind="examples",
        id=f"{requirement_id}-examples",
        subject=subject_node,
        examples=example_nodes,
        # ``including`` introduces illustrative members of the subject, not
        # independent obligations.  A directly supported umbrella is enough;
        # otherwise one related member can provide partial transfer.
        min_supporting_examples=1 if marker.re.pattern == _INCLUDING_LIST_RE.pattern else min(2, len(example_nodes)),
        modifiers=ExpressionModifiers(list_semantics="examples"),
        confidence=confidence,
    )
    if leading_components:
        leading_nodes = [
            _component_node(sentence, item, requirement_id, index, confidence)
            for index, item in enumerate(leading_components, start=1)
        ]
        expression: ExpressionNode = AllExpression(
            kind="all",
            id=f"{requirement_id}-all",
            children=[*leading_nodes, examples_expression],
            confidence=confidence,
        )
    else:
        expression = examples_expression
    return expression, [*leading_components, subject_component, *example_components]


def _equivalent_experience_component(sentence: _Sentence) -> _Component | None:
    match = _EQUIVALENT_EXPERIENCE_RE.search(sentence.text)
    if match is None:
        return None
    return _derived_component(
        sentence,
        match.group(0),
        "experience",
        sentence.start + match.start(),
        sentence.start + match.end(),
        confidence=0.78,
        source_text=match.group(0),
    )


def _education_expression(
    sentence: _Sentence,
    requirement_id: str,
    confidence: float,
) -> tuple[ExpressionNode, list[_Component]] | None:
    fields = _education_components(sentence)
    equivalent = _equivalent_experience_component(sentence)
    if len(fields) < 2 and equivalent is None:
        return None
    field_nodes = [
        _component_node(sentence, item, requirement_id, index, confidence)
        for index, item in enumerate(fields, start=1)
    ]
    field_alternatives: ExpressionNode | None
    if not field_nodes:
        field_alternatives = None
    elif len(field_nodes) == 1:
        field_alternatives = field_nodes[0]
    else:
        field_alternatives = AnyExpression(
            kind="any",
            id=f"{requirement_id}-education-any",
            children=field_nodes,
            modifiers=ExpressionModifiers(list_semantics="unknown"),
            confidence=confidence,
        )

    if equivalent is None:
        return field_alternatives, fields
    equivalent_node = _component_node(sentence, equivalent, requirement_id, len(fields) + 1, confidence)
    choices = [node for node in (field_alternatives, equivalent_node) if node is not None]
    if len(choices) == 1:
        expression = choices[0]
    else:
        expression = AnyExpression(
            kind="any",
            id=f"{requirement_id}-education-or-experience",
            children=choices,
            modifiers=ExpressionModifiers(list_semantics="unknown"),
            confidence=confidence,
        )
    return expression, [*fields, equivalent]


def _concept_group_id(components: Sequence[_Component]) -> str | None:
    canonical_ids = {
        component.concept.canonical_id
        for component in components
        if component.concept.canonical_id
    }
    return next(iter(canonical_ids)) if len(canonical_ids) == 1 else None


def _build_requirement(
    sentence: _Sentence,
    spans: Sequence[_EntitySpan],
    index: int,
    version: str,
    confidence: float,
    signals: list[CandidateFacingSignal],
    components: Sequence[_Component] | None = None,
) -> Requirement:
    requirement_id = f"req-{index:03d}"
    components = list(components if components is not None else _components_for(sentence, spans))
    education_result = _education_expression(sentence, requirement_id, confidence)
    if education_result is not None:
        expression, family_components = education_result
    else:
        examples_result = _examples_expression(sentence, components, requirement_id, confidence)
        if examples_result is not None:
            expression, family_components = examples_result
        else:
            components = _scope_trailing_domains(sentence, components)
            component_nodes = [
                _component_node(sentence, item, requirement_id, component_index, confidence)
                for component_index, item in enumerate(components, start=1)
            ]
            expression = _relation_tree(sentence, components, component_nodes, requirement_id, confidence)
            family_components = components
    classification = _candidate_facing_kind(sentence)
    importance, importance_confidence, importance_evidence = _importance(sentence, spans)
    section_start = sentence.section.heading_start if sentence.section.heading_start is not None else sentence.section.content_start
    section = SectionContext(
        title=sentence.section.title,
        purpose=sentence.section.purpose,
        confidence=sentence.section.confidence,
        source_start=section_start,
        source_end=max(section_start + 1, sentence.section.end),
    )
    source = RequirementSource(
        original_text=sentence.text,
        source_start=sentence.start,
        source_end=sentence.end,
        section=section,
        candidate_signals=signals,
        extraction_confidence=confidence,
        extractor_version=version,
    )
    return Requirement(
        id=requirement_id,
        source=source,
        importance=importance,
        importance_confidence=importance_confidence,
        importance_evidence=importance_evidence,
        family=_requirement_family(sentence, family_components),
        weight=0.5 if classification is CandidateFacingKind.CANDIDATE_EXPECTATION else 1.0,
        expression=expression,
        classification=classification,
        concept_group_id=_concept_group_id(family_components),
        contextual_modifiers=_contextual_modifiers_for(sentence),
    )


def extract_requirements_from_entities(
    job_description: str,
    model_output: Mapping[str, Any] | Sequence[Any],
    *,
    extractor_version: str = SCANNER_EXTRACTOR_VERSION,
) -> RequirementExtraction:
    """Normalize GLiNER spans while independently deciding sentence eligibility."""

    source = job_description or ""
    if not source.strip():
        return RequirementExtraction(
            status="failed",
            source_hash=hashlib.sha256(source.encode("utf-8")).hexdigest(),
            extractor_version=extractor_version,
            warnings=["empty_job_description"],
        )
    spans = _coerce_spans(source, model_output)
    requirements: list[Requirement] = []
    warnings: list[str] = []
    truncated = False
    for sentence in _all_sentences(source):
        eligible, confidence, signals = _candidate_eligibility(sentence, spans)
        if not eligible:
            if any(span.label in _CONCEPT_LABELS and _overlaps(span, sentence) for span in spans):
                warnings.append(f"concept_spans_not_promoted:{sentence.start}")
            continue
        if len(requirements) >= _MAX_REQUIREMENTS:
            truncated = True
            warnings.insert(0, "requirement_limit_exceeded")
            break
        components = _components_for(sentence, spans)
        if any(component.label == "derived_source_phrase" for component in components):
            warnings.append(f"uncertain_concept_fallback:{sentence.start}")
        requirements.append(
            _build_requirement(
                sentence,
                spans,
                len(requirements) + 1,
                extractor_version,
                confidence,
                signals,
                components,
            )
        )
    return RequirementExtraction(
        status="partial" if truncated else "evaluated",
        source_hash=hashlib.sha256(source.encode("utf-8")).hexdigest(),
        extractor_version=extractor_version,
        requirements=requirements,
        warnings=warnings[:100],
    )


@lru_cache(maxsize=64)
def _cached_provider_extraction(provider: object, source: str, version: str) -> RequirementExtraction:
    """Reuse the job interpretation across saves and scanner instances.

    Provider identity and its model/normalizer version fence the cache. Raised
    extraction failures are not cached, so a later scan can recover.
    """
    spans = provider.extract_raw_spans(source)  # type: ignore[attr-defined]
    return extract_requirements_from_entities(source, spans, extractor_version=version)


class ScannerRequirementExtractor:
    """New scanner extraction contract over the shared lazy GLiNER runtime."""

    def __init__(self, *, model: EntityModel | None = None, extractor_version: str = SCANNER_EXTRACTOR_VERSION) -> None:
        self.model = model
        self.extractor_version = extractor_version
        self._inference_lock = threading.Lock()

    def extract(self, job_description: str) -> RequirementExtraction:
        source = job_description or ""
        if not source.strip():
            return extract_requirements_from_entities(source, {}, extractor_version=self.extractor_version)
        if self.model is not None:
            try:
                with self._inference_lock:
                    output = self.model.extract_entities(
                        source,
                        MODEL_LABELS,
                        include_confidence=True,
                        include_spans=True,
                        overlap_policy="flat",
                    )
            except Exception as exc:
                logger.exception("scanner_requirement_extraction_failed")
                raise RequirementExtractionError() from exc
            return extract_requirements_from_entities(source, output, extractor_version=self.extractor_version)

        provider = get_requirement_extractor()
        extract_raw = getattr(provider, "extract_raw_spans", None)
        if not callable(extract_raw):
            raise RequirementExtractionError("The configured GLiNER provider cannot return raw entity spans")
        provider_version = configured_scanner_extractor_version(
            provider,
            contract_version=self.extractor_version,
        )
        if provider_version is None:
            provider_version = self.extractor_version
        try:
            hash(provider)
        except TypeError:
            # Custom providers need not implement a stable hash identity.
            spans = extract_raw(source)
            return extract_requirements_from_entities(source, spans, extractor_version=provider_version)
        return _cached_provider_extraction(provider, source, provider_version).model_copy(deep=True)


__all__ = [
    "SCANNER_EXTRACTOR_VERSION",
    "configured_scanner_extractor_version",
    "CandidateTextSegment",
    "ScannerRequirementExtractor",
    "candidate_facing_segments",
    "extract_requirements_from_entities",
]
