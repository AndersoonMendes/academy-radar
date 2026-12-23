// Tipos espelhando os schemas da API (backend/app/schemas).

export type Category = "EXAM" | "ASSIGNMENT" | "LAB" | "MATERIAL" | "ANNOUNCEMENT";
export type KanbanStatus = "INBOX" | "TODO" | "DOING" | "DONE" | "ARCHIVED";
export type FileType = "PDF" | "SLIDE" | "LINK" | "IMAGE";
export type StorageProvider = "GOOGLE_DRIVE" | "LOCAL_UPLOAD" | "EXTERNAL_URL";
export type ProcessingStatus = "PENDING" | "PROCESSED" | "FAILED" | "IGNORED";

export interface User {
  id: string;
  email: string;
  full_name: string;
  plan_tier: "FREE" | "PRO";
  classroom_connected: boolean;
}

export interface AuthConfig {
  google_enabled: boolean;
  dev_login_enabled: boolean;
}

export interface Course {
  id: string;
  name: string;
  code: string | null;
  term: string | null;
  invite_code: string | null;
  role: "STUDENT" | "CURATOR";
  color_hex: string;
  is_personal: boolean;
  from_classroom: boolean;
}

export interface CourseRef {
  id: string;
  name: string;
  color_hex: string;
}

export interface Attachment {
  id: string;
  title: string;
  file_type: FileType;
  storage_provider: StorageProvider;
  url: string;
  mime_type: string | null;
}

export interface Item {
  id: string;
  course: CourseRef;
  title: string;
  summary: string;
  category: Category;
  due_date: string | null;
  is_date_inferred: boolean;
  is_verified: boolean;
  kanban_status: KanbanStatus;
  personal_notes: string | null;
  attachments: Attachment[];
  created_at: string;
  is_overdue: boolean;
}

export interface Dashboard {
  metrics: {
    due_today: number;
    due_next_7_days: number;
    inbox: number;
    pending_verification: number;
    processing: number;
  };
  urgent: Item[];
  pending_verification: Item[];
}

export interface Material {
  id: string;
  title: string;
  file_type: FileType;
  storage_provider: StorageProvider;
  url: string;
  mime_type: string | null;
  item_id: string;
  item_title: string;
  created_at: string;
}

export interface MaterialGroup {
  course: CourseRef;
  materials: Material[];
}

export interface IngestAccepted {
  id: string;
  status: ProcessingStatus;
  source_type: string;
}

export interface IngestStatus {
  id: string;
  status: ProcessingStatus;
  source_type: string;
  created_at: string;
  processed_at: string | null;
  error_message: string | null;
  reason: string | null;
  items: {
    id: string;
    title: string;
    category: Category;
    course_name: string;
    due_date: string | null;
    is_date_inferred: boolean;
    outcome: "created" | "merged";
  }[];
}

export interface SyncAccepted {
  sync_id: string;
  courses_found: number;
}

export interface SyncStatus {
  sync_id: string;
  state: "RUNNING" | "DONE" | "FAILED";
  courses: number;
  new: number;
  existing: number;
  failed: number;
  error: string | null;
}
