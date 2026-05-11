export type EntryMode = "aligned_bam" | "raw_hifi";
export type RunMode = "single_mouse" | "cohort";
export type ContainerBackend = "docker" | "apptainer" | "none";

export type Sample = {
  sample_id: string;
  mouse_id: string;
  tissue: string;
  bam_path: string;
  bai_path?: string;
  reference_id?: string;
  replicate?: string;
  notes?: string;
};

export type PedigreeRelationship = {
  child: string;
  mother: string;
  father: string;
};

export type CohortMouse = {
  mouse_id: string;
  tissues: string[];
};

export type RunConfig = {
  schema_version: 1;
  run: {
    name: string;
    description?: string;
    output_root: string;
    mode: RunMode;
    dry_run?: boolean;
    max_workers?: number;
    threads_per_task?: number;
    mem_gb?: number;
    fail_fast?: boolean;
  };
  reference: {
    reference_id: string;
    fasta_path?: string;
    fai_path?: string;
    dict_path?: string;
  };
  inputs: {
    entry_mode: EntryMode;
    samples_manifest?: string;
    hifiraw_root?: string;
    aligned_root?: string;
    samples: Sample[];
  };
  cohort: {
    mice: CohortMouse[];
    pedigree: {
      enabled: boolean;
      relationships: PedigreeRelationship[];
    };
  };
  modules: Record<string, any>;
  containers: {
    backend: ContainerBackend;
    allow_native: boolean;
    images: Record<string, string>;
  };
  reporting: Record<string, never>;
};

export type ProjectDataSources = {
  aligned_root?: string;
  raw_hifi_root?: string;
  reference_fasta?: string;
};export type ProjectSummary = {
  name: string;
  slug: string;
  path: string;
  created_at: string;
};export type Project = {
  name: string;
  slug: string;
  description?: string;
  created_at: string;
  data_sources: ProjectDataSources;
  path: string;
};export type CatalogItem =
  | {
      kind: "aligned_bam";
      sample_id: string;
      bam_path: string;
      bai_path?: string | null;
    }
  | {
      kind: "raw_hifi_root";
      path: string;
    };export type ProjectCatalog = {
  created_at: string;
  items: CatalogItem[];
  issues: {
    missing_bai: string[];
  };
};