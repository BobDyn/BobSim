/** Presentation contract for an already resolved backend run plan. */
export interface RunSelection { vehicles: boolean; native: boolean }
export interface Vehicle { id: string; name: string }
export interface Analysis {
  id: string;
  name: string;
  model?: { fidelity?: string };
  parent_analysis_id?: string;
  specification?: [string, string | number][];
}
export interface RunCase { vehicle_id: string; analysis_id: string }
export interface CompiledSource { id: string; label: string }
export interface StudyPlan {
  name: string;
  vehicles: Vehicle[];
  analyses: Analysis[];
  run_plan?: { cases: RunCase[]; error?: string };
  operating_points?: { source_id: string; speeds: number[]; workers: number };
}
export interface RunStatus { active: boolean; submitting: boolean }
export interface RunReviewProps extends RunStatus {
  study: StudyPlan;
  selection: RunSelection;
  sources?: CompiledSource[];
  onChange: (selection: RunSelection) => void;
}
