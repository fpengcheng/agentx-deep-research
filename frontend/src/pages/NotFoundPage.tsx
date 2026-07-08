import { ActionRouterLink, SectionCard } from "@/shared/ui/Primitives";

export function NotFoundPage() {
  return (
    <SectionCard title="Page Not Found" description="The requested workspace page does not exist or is no longer available.">
      <div className="p-4">
      <ActionRouterLink to="/workspaces">
        Back to workspaces
      </ActionRouterLink>
      </div>
    </SectionCard>
  );
}
