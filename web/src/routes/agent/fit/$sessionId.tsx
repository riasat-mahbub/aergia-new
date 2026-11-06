import { createFileRoute } from "@tanstack/react-router";
import { HybridFitSessionPage } from "@/features/hybrid-fit";

export const Route = createFileRoute("/agent/fit/$sessionId")({
  component: HybridFitSessionRoute,
});

function HybridFitSessionRoute() {
  const { sessionId } = Route.useParams();
  return <HybridFitSessionPage sessionId={sessionId} />;
}
