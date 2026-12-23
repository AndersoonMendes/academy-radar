import {
  BookOpen,
  ClipboardList,
  FileText,
  FlaskConical,
  GraduationCap,
  Image as ImageIcon,
  Link as LinkIcon,
  Megaphone,
  Presentation,
  type LucideIcon,
} from "lucide-react";

import type { Category, FileType, KanbanStatus } from "@/lib/types";

export const CATEGORY: Record<Category, { label: string; icon: LucideIcon }> = {
  EXAM: { label: "Prova", icon: GraduationCap },
  ASSIGNMENT: { label: "Atividade", icon: ClipboardList },
  LAB: { label: "Laboratório", icon: FlaskConical },
  MATERIAL: { label: "Material", icon: BookOpen },
  ANNOUNCEMENT: { label: "Aviso", icon: Megaphone },
};

export const FILE_ICON: Record<FileType, LucideIcon> = {
  PDF: FileText,
  SLIDE: Presentation,
  LINK: LinkIcon,
  IMAGE: ImageIcon,
};

export const FILE_LABEL: Record<FileType, string> = {
  PDF: "PDF",
  SLIDE: "Slides",
  LINK: "Link",
  IMAGE: "Imagem",
};

export const COLUMNS: { status: KanbanStatus; label: string }[] = [
  { status: "INBOX", label: "Inbox" },
  { status: "TODO", label: "A Fazer" },
  { status: "DOING", label: "Fazendo" },
  { status: "DONE", label: "Concluído" },
];
