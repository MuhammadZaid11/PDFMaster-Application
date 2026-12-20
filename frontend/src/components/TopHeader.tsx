import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import type { NotificationItem, WorkspaceUserProfile } from '../types/document';
import { BellIcon, ChevronDownIcon, MenuIcon, SearchIcon } from './Icons';
import { StatusBadge } from './StatusBadge';

interface TopHeaderProps {
  searchQuery: string;
  onSearchChange: (value: string) => void;
  onOpenMenu: () => void;
  apiStatus: 'loading' | 'online' | 'offline';
  notifications: NotificationItem[];
  user: WorkspaceUserProfile;
}

const ROUTE_LABELS: Record<string, string> = {
  '/': 'Dashboard',
  '/documents': 'All Documents',
  '/recent': 'Recent',
  '/starred': 'Starred',
  '/shared': 'Shared',
  '/trash': 'Trash',
  '/settings': 'Settings',
};

export function TopHeader({
  searchQuery,
  onSearchChange,
  onOpenMenu,
  apiStatus,
  notifications,
  user,
}: TopHeaderProps) {
  const [openMenu, setOpenMenu] = useState<'notifications' | 'profile' | null>(null);
  const actionsRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const location = useLocation();

  const unreadCount = notifications.filter((item) => item.unread).length;

  const currentLabel = useMemo(() => {
    if (ROUTE_LABELS[location.pathname]) return ROUTE_LABELS[location.pathname];
    if (location.pathname.startsWith('/documents/')) return 'Document Workspace';
    return 'Workspace';
  }, [location.pathname]);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (actionsRef.current && !actionsRef.current.contains(event.target as Node)) {
        setOpenMenu(null);
      }
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpenMenu(null);
        searchRef.current?.blur();
      }
    }

    function handleShortcut(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const isTyping =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.isContentEditable;

      const shortcut =
        (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) ||
        (event.key === '/' && !isTyping);

      if (shortcut) {
        event.preventDefault();
        searchRef.current?.focus();
      }
    }

    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);
    document.addEventListener('keydown', handleShortcut);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
      document.removeEventListener('keydown', handleShortcut);
    };
  }, []);

  return (
    <header className="top-header">
      <div className="top-header__left">
        <button
          type="button"
          className="icon-btn top-header__menu-btn"
          onClick={onOpenMenu}
          aria-label="Open navigation menu"
        >
          <MenuIcon />
        </button>

        <div className="header-breadcrumb" aria-label="Breadcrumb">
          <span>Workspace</span>
          <span className="header-breadcrumb__slash">/</span>
          <strong>{currentLabel}</strong>
        </div>

        <div className="search-field" role="search">
          <SearchIcon className="search-field__icon" />
          <input
            ref={searchRef}
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search documents by name or folder…"
            aria-label="Search documents"
          />
          <kbd className="search-field__shortcut" aria-hidden="true">⌘ K</kbd>
        </div>
      </div>

      <div className="top-header__right" ref={actionsRef}>
        <div className="top-header__status">
          <StatusBadge status={apiStatus} />
        </div>

        <span className="header-divider" aria-hidden="true" />

        <div className="dropdown">
          <button
            type="button"
            className="icon-btn icon-btn--bordered"
            aria-label={`Notifications (${unreadCount} unread)`}
            aria-expanded={openMenu === 'notifications'}
            aria-haspopup="menu"
            onClick={() =>
              setOpenMenu((prev) => (prev === 'notifications' ? null : 'notifications'))
            }
          >
            <BellIcon />
            {unreadCount > 0 && <span className="dot-indicator" aria-hidden="true" />}
          </button>

          {openMenu === 'notifications' && (
            <div className="dropdown-panel" role="menu" aria-label="Notifications">
              <div className="dropdown-panel__header">
                <span>Notifications</span>
                <span className="dropdown-panel__meta">{unreadCount} new</span>
              </div>
              <ul className="notif-list">
                {notifications.map((item) => (
                  <li
                    key={item.id}
                    className={`notif-item ${item.unread ? 'notif-item--unread' : ''}`}
                  >
                    <div className="notif-item__top">
                      <strong>{item.title}</strong>
                      <span>{item.timeAgo}</span>
                    </div>
                    <p>{item.description}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="dropdown">
          <button
            type="button"
            className="profile-trigger"
            aria-expanded={openMenu === 'profile'}
            aria-haspopup="menu"
            aria-label="User profile menu"
            onClick={() =>
              setOpenMenu((prev) => (prev === 'profile' ? null : 'profile'))
            }
          >
            <span className="avatar" aria-hidden="true">
              {user.initials}
            </span>
            <span className="profile-trigger__text">
              <strong>{user.name}</strong>
              <span>{user.workspaceName}</span>
            </span>
            <ChevronDownIcon className="profile-trigger__chevron" />
          </button>

          {openMenu === 'profile' && (
            <div className="dropdown-panel dropdown-panel--narrow" role="menu">
              <div className="profile-summary">
                <strong>{user.name}</strong>
                <span>{user.email}</span>
                <span className="tier-pill tier-pill--r3">{user.roleLabel}</span>
              </div>
              <div className="dropdown-divider" />
              <Link
                to="/settings"
                role="menuitem"
                className="dropdown-item"
                onClick={() => setOpenMenu(null)}
              >
                Workspace Settings
              </Link>
              <Link
                to="/documents"
                role="menuitem"
                className="dropdown-item"
                onClick={() => setOpenMenu(null)}
              >
                All Documents
              </Link>
              <div className="dropdown-note">
                Authentication is not enabled yet (planned for R1 M1).
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
