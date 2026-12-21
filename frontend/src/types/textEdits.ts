/** Client contract for the text-edit API. */

export type TextEditMode = 'overlay' | 'inplace';
export type TextFontFamily = 'Helvetica' | 'Times' | 'Courier';
export type TextAlignment = 'left' | 'center' | 'right';

export interface TextEditOperation {
  /** 1-based page number in the current committed PDF. */
  page: number;
  /** New text to draw or substitute. */
  text: string;
  /** Overlay left edge in PDF points. */
  x?: number;
  /** Overlay baseline in PDF points, measured from the page bottom. */
  y?: number;
  /** In-place only: exact existing text to locate in the content stream. */
  find?: string;
  /** In-place only: which matching occurrence to replace. */
  occurrence?: number;
  /** In-place only: replace every exact match on the page. */
  replace_all?: boolean;
  /** Built-in PDF font family. Omit to keep the source font in in-place mode. */
  font_family?: TextFontFamily;
  /** Font size in PDF points. */
  font_size?: number;
  /** Hex color, e.g. #111827. */
  color?: string;
  bold?: boolean;
  italic?: boolean;
  align?: TextAlignment;
  /** Overlay wrap/cover width in PDF points. */
  max_width?: number;
  /** Overlay only: cover the target region before drawing. */
  cover?: boolean;
  /** Overlay only: hex fill color for the cover rectangle (default #FFFFFF). */
  cover_color?: string;
}

export interface TextEditsRequest {
  mode: TextEditMode;
  operations: TextEditOperation[];
  /** Optional optimistic-concurrency guard when a version id is available. */
  expected_base_version_id?: string;
}

/** Fully populated editor draft; `id` is UI-only and never sent to the API. */
export interface TextEditDraft extends TextEditOperation {
  id: string;
  page: number;
  text: string;
  x: number;
  y: number;
  find: string;
  occurrence: number;
  replace_all: boolean;
  font_family: TextFontFamily;
  font_size: number;
  color: string;
  bold: boolean;
  italic: boolean;
  align: TextAlignment;
  max_width: number;
  cover: boolean;
  cover_color: string;
}
