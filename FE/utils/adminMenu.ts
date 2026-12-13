// Admin sidebar order and landing path (owner 2026-12-13).
// Menu starts Events, Duplicates, Accounts; the rest keep the previous
// relative order (Users, Errors, Runs, Feedback, Settings). Opening
// Admin lands on Events, which still restores the last selected city.

export const ADMIN_LANDING_PATH = '/admin/events';
export const ADMIN_ACCOUNTS_PATH = '/admin/accounts';

export type AdminNavItem = {
  page: string;
  label: string;
  href: string;
  superAdminOnly: boolean;
};

export const ADMIN_NAV_ITEMS: AdminNavItem[] = [
  {
    page: 'events',
    label: 'Events',
    href: ADMIN_LANDING_PATH,
    superAdminOnly: false,
  },
  {
    page: 'duplicates',
    label: 'Duplicates',
    href: '/admin/duplicates',
    superAdminOnly: false,
  },
  {
    page: 'accounts',
    label: 'Accounts',
    href: ADMIN_ACCOUNTS_PATH,
    superAdminOnly: true,
  },
  { page: 'users', label: 'Users', href: '/admin/users', superAdminOnly: true },
  {
    page: 'errors',
    label: 'Errors',
    href: '/admin/errors',
    superAdminOnly: false,
  },
  { page: 'runs', label: 'Runs', href: '/admin/runs', superAdminOnly: true },
  {
    page: 'feedback',
    label: 'Feedback',
    href: '/admin/feedback',
    superAdminOnly: true,
  },
  {
    page: 'settings',
    label: 'Settings',
    href: '/admin/settings',
    superAdminOnly: true,
  },
];

export function adminNavItemsForAccess(isSuperAdmin: boolean): AdminNavItem[] {
  return ADMIN_NAV_ITEMS.filter((item) => isSuperAdmin || !item.superAdminOnly);
}
