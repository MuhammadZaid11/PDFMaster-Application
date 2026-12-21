/** Client contract for the overlay text-edit API. */

export interface TextEditOperation {
  /** 1-based page number in the current committed PDF. */
  page: number;
  /** Text drawn on top of the page. Existing text can be covered with `cover`. */
  text: string;
  /** Left edge in PDF points, measured from the page's left side. */
  x: number;
  /** Baseline in PDF points, measured from the page's bottom side. */
  y: number;
  /** Built-in Helvetica font size in PDF points. */
  font_size: number;
  /** Hex color, e.g. #111827. */
  color: string;
  /** Wrap width and optional white cover width in PDF points. */
  max_width: number;
  /** Cover the target region with white before drawing the new text. */
  cover: boolean;
}

export interface TextEditsRequest {
  operations: TextEditOperation[];
  /** Optional optimistic-concurrency guard when a version id is available. */
  expected_base_version_id?: string;
}
