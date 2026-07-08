import {
  createContext,
  type PropsWithChildren,
  useContext,
  useMemo,
  useState,
} from "react";

export type EvidenceDrawerTarget =
  | { kind: "global_evidence_ref"; ref: string }
  | { kind: "report_citation"; reportVersionId: string; citationKey: string }
  | { kind: "message_citation"; citationId: string }
  | { kind: "verification_finding"; findingId: string };

type EvidenceDrawerState = {
  target: EvidenceDrawerTarget | null;
  workspaceId: string | null;
  openEvidence: (workspaceId: string, target: EvidenceDrawerTarget) => void;
  closeEvidence: () => void;
};

const EvidenceDrawerContext = createContext<EvidenceDrawerState | null>(null);

export function EvidenceDrawerProvider({ children }: PropsWithChildren) {
  const [target, setTarget] = useState<EvidenceDrawerTarget | null>(null);
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);

  const value = useMemo(
    () => ({
      target,
      workspaceId,
      openEvidence: (wsId: string, t: EvidenceDrawerTarget) => {
        setWorkspaceId(wsId);
        setTarget(t);
      },
      closeEvidence: () => setTarget(null),
    }),
    [target, workspaceId],
  );

  return (
    <EvidenceDrawerContext.Provider value={value}>
      {children}
    </EvidenceDrawerContext.Provider>
  );
}

export function useEvidenceDrawer() {
  const value = useContext(EvidenceDrawerContext);
  if (!value) {
    throw new Error("useEvidenceDrawer must be used inside EvidenceDrawerProvider");
  }
  return value;
}
