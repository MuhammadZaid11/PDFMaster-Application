import type { PointerEvent as ReactPointerEvent } from 'react';
import type { TextEditDraft, TextEditMode } from '../../types/textEdits';
import {
  AlignCenterIcon,
  AlignLeftIcon,
  AlignRightIcon,
  BoldIcon,
  CloseIcon,
  GripVerticalIcon,
  ItalicIcon,
} from '../Icons';

const COLOR_PRESETS = [
  '#111827',
  '#FFFFFF',
  '#B91C1C',
  '#1D4ED8',
  '#047857',
  '#B45309',
  '#7C3AED',
] as const;

const CSS_FONT: Record<TextEditDraft['font_family'], string> = {
  Helvetica: 'Arial, Helvetica, sans-serif',
  Times: '"Times New Roman", Times, serif',
  Courier: '"Courier New", Courier, monospace',
};

interface TextEditBoxProps {
  draft: TextEditDraft;
  index: number;
  active: boolean;
  mode: TextEditMode;
  pageSize: { width: number; height: number };
  displayScale: number;
  busy: boolean;
  canDrag: boolean;
  onSelect: () => void;
  onChange: (patch: Partial<TextEditDraft>) => void;
  onRemove: () => void;
  onDragStart: (event: ReactPointerEvent<HTMLSpanElement>, draft: TextEditDraft) => void;
  onDragMove: (event: ReactPointerEvent<HTMLSpanElement>) => void;
  onDragEnd: (event: ReactPointerEvent<HTMLSpanElement>) => void;
}

export function TextEditBox({
  draft,
  index,
  active,
  mode,
  pageSize,
  displayScale,
  busy,
  canDrag,
  onSelect,
  onChange,
  onRemove,
  onDragStart,
  onDragMove,
  onDragEnd,
}: TextEditBoxProps) {
  const alignButtons = [
    { value: 'left' as const, Icon: AlignLeftIcon, label: 'Align left' },
    { value: 'center' as const, Icon: AlignCenterIcon, label: 'Align center' },
    { value: 'right' as const, Icon: AlignRightIcon, label: 'Align right' },
  ];

  return (
    <div
      className={`text-edit-box ${active ? 'text-edit-box--active' : ''}`}
      style={{
        left: `${(draft.x / pageSize.width) * 100}%`,
        top: `${((pageSize.height - draft.y) / pageSize.height) * 100}%`,
        fontSize: `${Math.min(96, Math.max(8, draft.font_size * displayScale))}px`,
        color: draft.color,
        fontFamily: CSS_FONT[draft.font_family],
        fontWeight: draft.bold ? 700 : 400,
        fontStyle: draft.italic ? 'italic' : 'normal',
      }}
      onMouseDown={(event) => event.stopPropagation()}
      onClick={(event) => {
        event.stopPropagation();
        onSelect();
      }}
    >
      <div className="text-edit-box__handle">
        <span
          className={`text-edit-box__drag ${canDrag ? '' : 'text-edit-box__drag--locked'}`}
          onPointerDown={canDrag ? (event) => onDragStart(event, draft) : undefined}
          onPointerMove={canDrag ? onDragMove : undefined}
          onPointerUp={canDrag ? onDragEnd : undefined}
          onPointerCancel={canDrag ? onDragEnd : undefined}
          title={canDrag ? 'Drag to move' : 'In-place edits stay on their source position'}
        >
          <GripVerticalIcon width={13} height={13} />
          {mode === 'inplace' ? 'Replace' : 'Text'} {index + 1}
        </span>
        <button
          type="button"
          className="text-edit-box__remove"
          onClick={onRemove}
          disabled={busy}
          aria-label={`Remove text edit ${index + 1}`}
        >
          <CloseIcon width={13} height={13} />
        </button>
      </div>

      {mode === 'inplace' && (
        <label className="text-edit-box__find">
          Find
          <input
            value={draft.find}
            placeholder="Existing text"
            onChange={(event) => onChange({ find: event.target.value })}
            disabled={busy}
            aria-label={`Existing text for replacement ${index + 1}`}
          />
        </label>
      )}

      <textarea
        className="text-edit-box__input"
        value={draft.text}
        rows={Math.max(1, Math.min(5, Math.ceil(draft.text.length / 28) || 1))}
        placeholder={mode === 'inplace' ? 'Type replacement text…' : 'Type new text…'}
        style={{ textAlign: draft.align }}
        onChange={(event) => onChange({ text: event.target.value })}
        onFocus={onSelect}
        disabled={busy}
        aria-label={`Text for edit ${index + 1}`}
      />

      <div className="text-edit-box__controls">
        <label className="text-edit-box__family">
          Font
          <select
            value={draft.font_family}
            onChange={(event) =>
              onChange({ font_family: event.target.value as TextEditDraft['font_family'] })
            }
            disabled={busy}
          >
            <option value="Helvetica">Helvetica</option>
            <option value="Times">Times</option>
            <option value="Courier">Courier</option>
          </select>
        </label>
        <label>
          Size
          <input
            type="number"
            min={4}
            max={96}
            value={draft.font_size}
            onChange={(event) =>
              onChange({ font_size: Number(event.target.value) || 12 })
            }
            disabled={busy}
          />
        </label>
        <div className="text-edit-box__toggle-group" role="group" aria-label="Font style">
          <button
            type="button"
            className={draft.bold ? 'is-active' : ''}
            onClick={() => onChange({ bold: !draft.bold })}
            disabled={busy}
            aria-pressed={draft.bold}
            title="Bold"
          >
            <BoldIcon width={13} height={13} />
          </button>
          <button
            type="button"
            className={draft.italic ? 'is-active' : ''}
            onClick={() => onChange({ italic: !draft.italic })}
            disabled={busy}
            aria-pressed={draft.italic}
            title="Italic"
          >
            <ItalicIcon width={13} height={13} />
          </button>
        </div>
        <div className="text-edit-box__toggle-group" role="group" aria-label="Alignment">
          {alignButtons.map(({ value, Icon, label }) => (
            <button
              key={value}
              type="button"
              className={draft.align === value ? 'is-active' : ''}
              onClick={() => onChange({ align: value })}
              disabled={busy}
              aria-pressed={draft.align === value}
              title={label}
            >
              <Icon width={13} height={13} />
            </button>
          ))}
        </div>
      </div>

      <div className="text-edit-box__colors" role="group" aria-label="Text color">
        {COLOR_PRESETS.map((color) => (
          <button
            key={color}
            type="button"
            className={`text-edit-box__swatch ${draft.color.toLowerCase() === color.toLowerCase() ? 'is-active' : ''}`}
            style={{ backgroundColor: color }}
            onClick={() => onChange({ color })}
            disabled={busy}
            aria-label={`Use color ${color}`}
            title={color}
          />
        ))}
        <label className="text-edit-box__custom-color" title="Custom color">
          <input
            type="color"
            value={draft.color}
            onChange={(event) => onChange({ color: event.target.value })}
            disabled={busy}
            aria-label="Custom text color"
          />
        </label>
      </div>

      {mode === 'inplace' ? (
        <div className="text-edit-box__match">
          <label>
            Occurrence
            <input
              type="number"
              min={1}
              max={100}
              value={draft.occurrence}
              onChange={(event) =>
                onChange({ occurrence: Number(event.target.value) || 1 })
              }
              disabled={busy || draft.replace_all}
            />
          </label>
          <label className="text-edit-box__cover">
            <input
              type="checkbox"
              checked={draft.replace_all}
              onChange={(event) => onChange({ replace_all: event.target.checked })}
              disabled={busy}
            />
            Replace all
          </label>
        </div>
      ) : (
        <div className="text-edit-box__match">
          <label className="text-edit-box__cover">
            <input
              type="checkbox"
              checked={draft.cover}
              onChange={(event) => onChange({ cover: event.target.checked })}
              disabled={busy}
            />
            Cover existing text
          </label>
        </div>
      )}
    </div>
  );
}
