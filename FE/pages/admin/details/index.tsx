import React, { useState, useEffect } from 'react';
import AdminSideBar from '../../../components/Admin/AdminSideBar';
import {
  AccountDetailCard,
  normalizeAccountDetail,
} from '../../../components/Admin/AccountDetailsEditor';
import {
  adminMainPaneClass,
  adminPageTitleClass,
} from '../../../utils/adminMobileLayout';
import {
  readAdminAccounts,
  readAccountDetails,
  readDetailFields,
  requestMiddleware,
} from '../../../services/lib/admin';
import {
  showLoadingDialog,
  hideLoadingDialog,
} from '../../../store/actions/loadingState';
import { useStore } from '../../../store/store';
import { Account } from '../../../interface/objects/simpleObject';
import {
  AccountDetail,
  DetailFieldOption,
} from '../../../interface/adminInterface';
import LoadingDialog from '../../../components/overlay/LoadingDialog';

export default function AdminDetailsPage() {
  const [state, dispatch] = useStore();
  const { loader } = state;

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [details, setDetails] = useState<AccountDetail[]>([]);
  const [fieldOptions, setFieldOptions] = useState<DetailFieldOption[]>([]);
  const [search, setSearch] = useState('');
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      if (!(await requestMiddleware(dispatch))) return;

      showLoadingDialog()(dispatch);
      let timedOut = false;
      const watchdog = window.setTimeout(() => {
        timedOut = true;
        hideLoadingDialog()(dispatch);
        if (!cancelled) {
          setLoadError('Request timed out. Please refresh (or check the API).');
        }
      }, 45000);

      try {
        const [accountsRes, detailsRes, fieldsRes] = await Promise.all([
          readAdminAccounts(),
          readAccountDetails(),
          readDetailFields(),
        ]);

        if (cancelled || timedOut) return;

        if (accountsRes.status === 200) {
          setAccounts(accountsRes.data as Account[]);
        }
        if (detailsRes.status === 200) {
          const detailsData = (detailsRes.data?.data ?? detailsRes.data) as unknown;
          const detailsArr = Array.isArray(detailsData) ? detailsData : [];
          setDetails(
            detailsArr
              .map((d) => normalizeAccountDetail(d))
              .filter((d): d is AccountDetail => !!d)
          );
        }
        if (fieldsRes.status === 200) {
          const fieldsData = (fieldsRes.data?.data ?? fieldsRes.data) as unknown;
          setFieldOptions(Array.isArray(fieldsData) ? (fieldsData as DetailFieldOption[]) : []);
        }
      } catch (e) {
        console.error('Error loading details page:', e);
        if (!cancelled) setLoadError('Failed to load data. Please refresh.');
      } finally {
        window.clearTimeout(watchdog);
        if (!timedOut) hideLoadingDialog()(dispatch);
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const filteredAccounts = accounts.filter((a) =>
    (a.user ?? '').toLowerCase().includes(search.toLowerCase())
  );

  const getDetailsForAccount = (accountId: number) =>
    (details ?? []).filter((d) => d?.account === accountId);

  const handleDetailCreated = (detail: AccountDetail) => {
    const normalized = normalizeAccountDetail(detail);
    if (!normalized) return;
    setDetails((prev) => [...(prev ?? []), normalized]);
  };

  const handleDetailUpdated = (updated: AccountDetail) => {
    const raw =
      updated && typeof updated === 'object' && 'data' in (updated as any)
        ? (updated as any).data ?? updated
        : updated;
    const normalized = normalizeAccountDetail(raw);
    if (!normalized) return;
    setDetails((prev) => (prev ?? []).map((d) => (d?.id === normalized.id ? normalized : d)));
  };

  const handleDetailDeleted = (id: number) => {
    setDetails((prev) => (prev ?? []).filter((d) => d?.id !== id));
  };

  return (
    <div className="w-full flex h-full font-montserrat overflow-hidden">
      <AdminSideBar currentPage="details" />

      <div className={adminMainPaneClass("px-4 pb-0 md:p-8 md:pb-0 overflow-y-auto")}>
        <nav className="border-b-4 border-beaming-orange mb-6">
          <div className={adminPageTitleClass("pb-3")}>Account Details</div>
        </nav>

        <p className="text-sm text-gray-400 mb-5 px-1 max-w-2xl">
          Store field overrides per account.{' '}
          <span className="text-blue-400 font-medium">Fallback</span> is only used
          when the AI returns nothing for that field.{' '}
          <span className="text-beaming-orange font-medium">Overwrite</span> replaces
          what the AI extracted.{' '}
          <span className="text-beaming-orange font-medium">Add</span> is only for
          Genres and Offerings: it keeps the flyer values and appends the account
          value if it is not already there.
        </p>

        {loadError && (
          <div className="bg-red-900/40 border border-red-700 rounded-lg px-4 py-3 text-red-300 text-sm mb-4">
            {loadError}
          </div>
        )}

        {/* Search */}
        <div className="mb-5">
          <input
            className="!bg-slate-900 !border !border-slate-700 rounded-xl px-4 py-2 !text-black placeholder:!text-slate-400 caret:!text-slate-100 text-sm w-64 outline-none !focus:!border-beaming-orange transition-colors"
            placeholder="Search accounts…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {/* Account cards */}
        <div className="flex flex-col gap-3 pb-10">
          {filteredAccounts.length === 0 && !loader.isVisible && (
            <p className="text-gray-500 text-sm">No accounts found.</p>
          )}
          {filteredAccounts.map((account) => (
            <AccountDetailCard
              key={account.id}
              account={account}
              details={getDetailsForAccount(account.id)}
              fieldOptions={fieldOptions}
              onDetailCreated={handleDetailCreated}
              onDetailUpdated={handleDetailUpdated}
              onDetailDeleted={handleDetailDeleted}
            />
          ))}
        </div>
      </div>

      {loader.isVisible && <LoadingDialog />}
    </div>
  );
}
