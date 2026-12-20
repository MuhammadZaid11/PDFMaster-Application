import { NavLink } from 'react-router-dom';
import logoUrl from '../assets/logo-transparent.png';
import { formatFileSize, MOCK_USER_PROFILE } from '../data/mockDocuments';
import {
  ChevronDownIcon,
  ClockIcon,
  CloseIcon,
  CloudIcon,
  FileTextIcon,
  HomeIcon,
  SettingsIcon,
  StarIcon,
  TrashIcon,
  UsersIcon,
} from './Icons';

interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
  counts: {
    all: number;
    starred: number;
    shared: number;
    trash: number;
  };
  storageBytes: number;
}

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: HomeIcon, end: true },
  { to: '/documents', label: 'All Documents', icon: FileTextIcon, countKey: 'all' as const },
  { to: '/recent', label: 'Recent', icon: ClockIcon },
  { to: '/starred', label: 'Starred', icon: StarIcon, countKey: 'starred' as const },
  { to: '/shared', label: 'Shared', icon: UsersIcon, countKey: 'shared' as const },
  { to: '/trash', label: 'Trash', icon: TrashIcon, countKey: 'trash' as const },
];

const STORAGE_LIMIT_BYTES = 140 * 1024 * 1024;

export function Sidebar({ isOpen, onClose, counts, storageBytes }: SidebarProps) {
  const appName = import.meta.env.VITE_APP_NAME?.trim() || 'PDFMaster';
  const storagePercent = Math.min(
    100,
    Math.max(2, Math.round((storageBytes / STORAGE_LIMIT_BYTES) * 100)),
  );

  return (
    <>
      {isOpen && (
        <div
          className="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`sidebar ${isOpen ? 'sidebar--open' : ''}`}
        aria-label="Primary navigation"
      >
        <div className="sidebar__brand">
          <div className="brand">
            <div className="brand__logo-stack">
              <img src={logoUrl} alt={appName} className="brand__logo-image" />
              <span className="brand__tag">PDF Productivity Suite</span>
            </div>
          </div>
          <span className="brand__preview">PREVIEW</span>
          <button
            type="button"
            className="icon-btn sidebar__close"
            onClick={onClose}
            aria-label="Close navigation menu"
          >
            <CloseIcon />
          </button>
        </div>

        <div className="sidebar__scroll">
          <div className="sidebar-workspace" role="group" aria-label="Current workspace">
            <span className="sidebar-workspace__avatar">
              {MOCK_USER_PROFILE.initials}
            </span>
            <div className="sidebar-workspace__text">
              <strong>{MOCK_USER_PROFILE.workspaceName}</strong>
              <span>Local preview environment</span>
            </div>
            <ChevronDownIcon width={15} height={15} />
          </div>

          <nav className="sidebar__nav">
            <p className="nav-caption">Workspace</p>
            <ul className="nav-list">
              {NAV_ITEMS.map(({ to, label, icon: Icon, end, countKey }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={end}
                    onClick={onClose}
                    className={({ isActive }) =>
                      `nav-link ${isActive ? 'nav-link--active' : ''}`
                    }
                  >
                    <Icon className="nav-link__icon" />
                    <span className="nav-link__label">{label}</span>
                    {countKey !== undefined && counts[countKey] > 0 && (
                      <span className="nav-link__badge">{counts[countKey]}</span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>

            <p className="nav-caption">System</p>
            <ul className="nav-list">
              <li>
                <NavLink
                  to="/settings"
                  onClick={onClose}
                  className={({ isActive }) =>
                    `nav-link ${isActive ? 'nav-link--active' : ''}`
                  }
                >
                  <SettingsIcon className="nav-link__icon" />
                  <span className="nav-link__label">Settings</span>
                </NavLink>
              </li>
            </ul>
          </nav>
        </div>

        <div className="sidebar__footer">
          <div className="storage-card">
            <div className="storage-card__head">
              <span>Storage preview</span>
              <CloudIcon width={16} height={16} />
            </div>
            <div className="storage-card__row">
              <strong>{formatFileSize(storageBytes)}</strong>
              <span>of 140 MB</span>
            </div>
            <div className="storage-bar" aria-hidden="true">
              <div className="storage-bar__fill" style={{ width: `${storagePercent}%` }} />
            </div>
            <p className="storage-card__hint">Local files + JSON metadata · S3 in R2</p>
          </div>
          <div className="sidebar__meta">
            <span className="meta-dot" aria-hidden="true" />
            No auth · Local mode
          </div>
        </div>
      </aside>
    </>
  );
}
