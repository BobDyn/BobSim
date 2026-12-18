/** Presentation contract shared by all simulation execution adapters. */
export interface RunSelection { analyses: string[] }
export interface Vehicle { id: string; name: string }
export interface Analysis {
  id: string;
  name: string;
  model?: { fidelity?: string };
  parent_analysis_id?: string;
  specification?: [string, string | number][];
  vehicles: Vehicle[];
  scope?: string;
  requires?: string[];
  case_count: number;
  error?: string;
}
export interface StudyPlan { name: string; analyses: Analysis[] }
export interface RunStatus { active: boolean; submitting: boolean }
export interface RunReviewProps extends RunStatus {
  study: StudyPlan;
  selection: RunSelection;
  onChange: (selection: RunSelection) => void;
}
