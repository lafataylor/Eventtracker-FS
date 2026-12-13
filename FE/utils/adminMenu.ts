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

// Selected admin menu item (owner 2026-12-13). The orange used to fill the
// whole row with almost no space around the word. Keep the row a full-width
// click target, but paint only a label-sized orange pill with comfortable
// padding. pl-6 on the row plus px-4 on the pill keeps the label at the
// same left inset as unselected items (pl-10).
export function adminNavRowClass(selected: boolean): string {
  if (selected) {
    return 'py-2 w-full flex items-center pl-6 hover:cursor-pointer';
  }
  return 'hover:bg-beaming-orange-dark py-4 rounded-lg w-full flex pl-10 hover:cursor-pointer';
}

export function adminNavSelectedPillClass(): string {
  return 'inline-flex items-center w-fit bg-beaming-orange-dark rounded-lg px-4 py-2';
}
