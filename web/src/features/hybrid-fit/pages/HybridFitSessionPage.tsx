import { Download } from "lucide-react";
import { Link } from "@tanstack/react-router";

export interface HybridFitSessionPageProps {
  sessionId: string;
}

export default function HybridFitSessionPage({ sessionId }: HybridFitSessionPageProps) {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <section className="w-full max-w-lg rounded-lg border border-app-rule bg-app-surface p-6 shadow-sm">
        <h1 className="text-2xl font-bold text-app-ink">Review job fit manually</h1>
        <p className="mt-3 text-sm leading-6 text-app-ink-2">
          This optional session lets your coding agent check the scanner’s requirement inventory against the saved job and linked CV. It does not edit your CV or replace the original scanner score.
        </p>
        <p className="mt-4 rounded-md bg-app-canvas px-3 py-2 text-xs text-app-ink-3">Session: {sessionId}</p>
        <p className="mt-4 text-xs leading-5 text-app-ink-3">
          Return to the application and copy the setup prompt from the manual hybrid fit panel. This page does not load or display the one-time code.
        </p>
        <p className="mt-3 text-xs leading-5 text-app-ink-3">
          First time? Download the official <code>aergia-fit</code> bundle and install it in your agent&apos;s skills directory. Ask before installing it outside the workspace you authorized.
        </p>
        <div className="mt-6 flex flex-wrap items-center gap-4">
          <a href="/api/v1/hybrid-fit/skill.zip" download className="inline-flex items-center gap-1 rounded-md bg-app-primary px-3 py-2 text-sm font-medium text-white hover:bg-app-primary-hover">
            Download fit skill <Download className="h-4 w-4" />
          </a>
          <Link to="/applications" className="inline-flex text-sm font-medium text-app-primary hover:underline">
            Return to Aergia
          </Link>
        </div>
      </section>
    </main>
  );
}
