import { useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import {
  ActivityIcon,
  CloudIcon,
  KeyboardIcon,
  LockIcon,
  PaletteIcon,
  ShieldCheckIcon,
  SlidersIcon,
  SparklesIcon,
} from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';
import { MOCK_USER_PROFILE } from '../data/mockDocuments';
import type { WorkspaceOutletContext } from '../layouts/AppLayout';

interface ToggleRowProps {
  title: string;
  description: string;
  checked: boolean;
  badge?: string;
  onToggle: () => void;
}

function ToggleRow({ title, description, checked, badge, onToggle }: ToggleRowProps) {
  return (
    <div className="setting-row">
      <div className="setting-row__text">
        <div className="setting-row__title">
          <strong>{title}</strong>
          {badge && <span className="mini-tag">{badge}</span>}
        </div>
        <p>{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={title}
        className={`switch ${checked ? 'switch--on' : ''}`}
        onClick={onToggle}
      >
        <span className="switch__thumb" />
      </button>
    </div>
  );
}

export function SettingsPage() {
  const { healthState, retryHealth, onShowNotice } = useOutletContext<WorkspaceOutletContext>();
  const [preferences, setPreferences] = useState({
    compactMode: false,
    showPageNumbers: true,
    autoOpenOrganizer: false,
  });

  function updatePreference(key: keyof typeof preferences, label: string) {
    const next = !preferences[key];
    setPreferences((prev) => ({ ...prev, [key]: next }));
    onShowNotice(`${label} ${next ? 'enabled' : 'disabled'} (preview only)`);
  }

  return (
    <div className="page-stack">
      <section className="settings-hero">
        <span className="settings-hero__icon" aria-hidden="true">
          <SparklesIcon width={22} height={22} />
        </span>
        <div>
          <p className="eyebrow">Workspace Configuration</p>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">
            Shape your PDF workspace. Authentication, billing, and team roles are planned for later
            milestones.
          </p>
        </div>
      </section>

      <div className="settings-grid">
        <section className="section-card settings-profile-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Identity</p>
              <h2>Profile &amp; Workspace</h2>
            </div>
            <span className="tier-pill tier-pill--r3">Preview</span>
          </div>

          <div className="profile-block">
            <span className="profile-block__avatar" aria-hidden="true">
              {MOCK_USER_PROFILE.initials}
            </span>
            <div>
              <strong>{MOCK_USER_PROFILE.name}</strong>
              <span>{MOCK_USER_PROFILE.email}</span>
              <span className="tier-pill tier-pill--r1">{MOCK_USER_PROFILE.roleLabel}</span>
            </div>
          </div>

          <dl className="meta-grid">
            <div>
              <dt>Workspace</dt>
              <dd>{MOCK_USER_PROFILE.workspaceName}</dd>
            </div>
            <div>
              <dt>Storage mode</dt>
              <dd>Local filesystem + JSON</dd>
            </div>
          </dl>
        </section>

        <section className="section-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Connection</p>
              <h2>API Status</h2>
            </div>
            <StatusBadge status={healthState.status} />
          </div>

          <div className="settings-status-panel">
            <span className="settings-status-panel__icon" aria-hidden="true">
              <ActivityIcon width={20} height={20} />
            </span>
            <div>
              <p>
                {healthState.status === 'online'
                  ? `Connected to ${healthState.data.service} v${healthState.data.version}`
                  : healthState.status === 'offline'
                    ? healthState.error
                    : 'Checking connection…'}
              </p>
              <span className="section-card__meta">
                {healthState.status === 'online' ? healthState.data.environment : 'Local preview'}
              </span>
            </div>
          </div>

          <p className="section-card__meta">
            Base URL is configured via <code>VITE_API_BASE_URL</code> in <code>.env.local</code>.
          </p>
          <button type="button" className="btn-secondary btn-sm" onClick={retryHealth}>
            Re-check Health
          </button>
        </section>

        <section className="section-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Preferences</p>
              <h2>Workspace Behavior</h2>
            </div>
            <SlidersIcon width={18} height={18} />
          </div>

          <div className="settings-toggle-list">
            <ToggleRow
              title="Compact document cards"
              description="Fit more PDFs into the library grid."
              checked={preferences.compactMode}
              badge="Preview"
              onToggle={() => updatePreference('compactMode', 'Compact cards')}
            />
            <ToggleRow
              title="Show page numbers"
              description="Display page badges on thumbnails and viewer controls."
              checked={preferences.showPageNumbers}
              onToggle={() => updatePreference('showPageNumbers', 'Page numbers')}
            />
            <ToggleRow
              title="Open organizer by default"
              description="Land in page management after opening a document."
              checked={preferences.autoOpenOrganizer}
              badge="Preview"
              onToggle={() => updatePreference('autoOpenOrganizer', 'Auto organizer')}
            />
          </div>
        </section>

        <section className="section-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Appearance</p>
              <h2>Theme</h2>
            </div>
            <PaletteIcon width={18} height={18} />
          </div>
          <div className="theme-swatches" role="group" aria-label="Theme preview">
            <button type="button" className="theme-swatch theme-swatch--active">
              <span className="theme-swatch__preview theme-swatch__preview--light" />
              <strong>Light</strong>
              <span>Active</span>
            </button>
            <button type="button" className="theme-swatch" disabled>
              <span className="theme-swatch__preview theme-swatch__preview--dark" />
              <strong>Dark</strong>
              <span>Soon</span>
            </button>
            <button type="button" className="theme-swatch" disabled>
              <span className="theme-swatch__preview theme-swatch__preview--system" />
              <strong>System</strong>
              <span>Soon</span>
            </button>
          </div>
        </section>

        <section className="section-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Infrastructure</p>
              <h2>Storage &amp; Uploads</h2>
            </div>
            <CloudIcon width={18} height={18} />
          </div>
          <dl className="meta-grid">
            <div>
              <dt>Max file size</dt>
              <dd>50 MB</dd>
            </div>
            <div>
              <dt>Accepted format</dt>
              <dd>application/pdf</dd>
            </div>
            <div>
              <dt>Metadata</dt>
              <dd>Local JSON files</dd>
            </div>
            <div>
              <dt>Object storage</dt>
              <dd>AWS S3 · planned</dd>
            </div>
          </dl>
        </section>

        <section className="section-card">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Access</p>
              <h2>Security</h2>
            </div>
            <LockIcon width={18} height={18} />
          </div>
          <ul className="security-list">
            <li>
              <ShieldCheckIcon width={16} height={16} />
              <span>Request IDs and structured error envelopes</span>
            </li>
            <li>
              <ShieldCheckIcon width={16} height={16} />
              <span>PDF signature, MIME, and size validation on upload</span>
            </li>
            <li>
              <KeyboardIcon width={16} height={16} />
              <span>Authentication and RBAC are not active in this preview</span>
            </li>
          </ul>
        </section>

        <section className="section-card settings-card--full">
          <div className="section-card__header">
            <div>
              <p className="section-eyebrow">Roadmap</p>
              <h2>Planned Enterprise Controls</h2>
              <p className="section-card__meta">
                The current shell is intentionally unauthenticated and local-only.
              </p>
            </div>
          </div>
          <ul className="roadmap-list">
            <li>
              <span className="tier-pill tier-pill--r1">R1 · MVP</span>
              Email/password auth with JWT, rotating HttpOnly refresh cookies, personal library,
              version history, and server-side page operations.
            </li>
            <li>
              <span className="tier-pill tier-pill--r2">R2 · Later</span>
              Multi-user workspaces, RBAC (Owner/Admin/Editor/Viewer), append-only audit logs,
              AWS S3 storage, and PAdES signatures.
            </li>
            <li>
              <span className="tier-pill tier-pill--r3">R3 · Enterprise</span>
              SAML/OIDC SSO, SCIM provisioning, enforced MFA/Passkeys, legal hold, and SIEM
              streaming.
            </li>
          </ul>
        </section>
      </div>
    </div>
  );
}
