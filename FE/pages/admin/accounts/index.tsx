import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/router';
import { BiSortAlt2 } from 'react-icons/bi';
import { FiFilter, FiSearch } from 'react-icons/fi';

import AdminSideBar from '../../../components/Admin/AdminSideBar';
import FollowingListFetchModal from '../../../components/Admin/FollowingListFetchModal';
import { AccountDetailsDialog } from '../../../components/Admin/AccountDetailsEditor';
import ManageAccountsCitySelect from '../../../components/Admin/ManageAccountsCitySelect';
import ManageAccountsRow from '../../../components/Admin/ManageAccountsRow';
import NewCityDialog, {
  EditableCity,
  NewCityResult,
} from '../../../components/Admin/NewCityDialog';
import DeletionConfirmationOverlay from '../../../components/Admin/DeletionConfirmationOverlay';
import InfoOverlay from '../../../components/Admin/InfoOverlay';
import LoadingDialog from '../../../components/overlay/LoadingDialog';
import ActionDialog from '../../../components/overlay/ActionDialog';
import { Account } from '../../../interface/objects/simpleObject';
import { useStore } from '../../../store/store';
import {
  hideActionDialog,
  showActionDialog,
} from '../../../store/actions/actionDialog';
import {
  hideLoadingDialog,
  showLoadingDialog,
} from '../../../store/actions/loadingState';
import { HIDE_INFO_OVERLAY } from '../../../store/actions/type';
import {
  addUser,
  deleteAdminAccounts,
  readAdminAccounts,
  readAdminCities,
  requestMiddleware,
  ServedCityPayload,
} from '../../../services/lib/admin';
import { isSuperAdminEmail } from '../../../utils/superAdmin';
import { ADMIN_LANDING_PATH } from '../../../utils/adminMenu';
import {
  adminMainPaneClass,
  adminPageTitleClass,
} from '../../../utils/adminMobileLayout';
import { mergeRegistryCityCenters } from '../../../utils/cityRegion';
import {
  ALL_CITIES,
  AccountFilterKind,
  AccountSortKey,
  DEFAULT_ACCOUNT_SORT_KEY,
  KNOWN_MANAGE_CITIES,
  NEW_CITY_OPTION,
  accountExistsInCity,
  buildCityOptions,
  canAddWithSelectedCity,
  canEditSelectedCityAliases,
  filterAccountsByCity,
  filterAccountsByKind,
  filterAccountsBySearch,
  findEditableCityRow,
  formatAccountsAddedDialog,
  igHandleInputAutofillProps,
  parseAccountUsernames,
  parseAccountsFromFollowingList,
  parseAccountsFromImportFile,
  readRememberedCity,
  sortManageAccounts,
  writeRememberedCity,
} from '../../../utils/manageAccountsUi';

const FILTER_OPTIONS: { value: AccountFilterKind; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'feed', label: 'Feed' },
  { value: 'stories', label: 'Stories' },
  { value: 'paused', label: 'Paused' },
];

const SORT_OPTIONS: { value: AccountSortKey; label: string }[] = [
  { value: 'name_asc', label: 'Name (A to Z)' },
  { value: 'name_desc', label: 'Name (Z to A)' },
  { value: 'creation_desc', label: 'Date added (newest)' },
  { value: 'creation_asc', label: 'Date added (oldest)' },
  { value: 'lastrun_desc', label: 'Last run (newest)' },
  { value: 'lastrun_asc', label: 'Last run (oldest)' },
];

const Index = () => {
  const [state, dispatch] = useStore();
  const { loader, actionDialog, auth } = state;
  const { overlay } = auth;
  const router = useRouter();

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [selectedCity, setSelectedCity] = useState<string>(ALL_CITIES);
  const [cityReady, setCityReady] = useState(false);
  const [knownCities, setKnownCities] = useState<string[]>([
    ...KNOWN_MANAGE_CITIES,
  ]);
  const [cityRows, setCityRows] = useState<ServedCityPayload[]>([]);
  const [showNewCity, setShowNewCity] = useState(false);
  const [editingCity, setEditingCity] = useState<EditableCity | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterKind, setFilterKind] = useState<AccountFilterKind>('all');
  const [sortKey, setSortKey] = useState<AccountSortKey>(DEFAULT_ACCOUNT_SORT_KEY);
  const [showSort, setShowSort] = useState(false);
  const [showFilter, setShowFilter] = useState(false);
  const [addInput, setAddInput] = useState('');
  const [addError, setAddError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [isFollowingListFetchModalOpen, setIsFollowingListFetchModalOpen] =
    useState(false);
  const addInputRef = useRef<HTMLInputElement>(null);
  const accountsFileInputRef = useRef<HTMLInputElement>(null);
  // Commit typed text before POST — avoid the old chip-composer race where
  // blur/click saw a stale list (account-management-review.md §6).
  const addInputValueRef = useRef('');

  const [deleteTarget, setDeleteTarget] = useState<Account | null>(null);
  const [detailsTarget, setDetailsTarget] = useState<Account | null>(null);
  const [deletionResult, setDeletionResult] = useState({
    success: false,
    count: 0,
    error: null as string | null,
  });

  useEffect(() => {
    const adminEmailFromSession = localStorage.getItem('adminEmail');
    if (!isSuperAdminEmail(adminEmailFromSession)) {
      router.push(ADMIN_LANDING_PATH);
      return;
    }
    setSelectedCity(readRememberedCity(localStorage));
    setCityReady(true);
  }, [router]);

  const refreshAccounts = async () => {
    if (!(await requestMiddleware(dispatch))) return;
    showLoadingDialog()(dispatch);
    try {
      const res = await readAdminAccounts();
      if (res.status === 200) {
        const fetched: Account[] = res.data;
        fetched.forEach((account) => {
          if (!('status' in account) || !account.status) {
            account.status = 'Tracking';
          }
        });
        setAccounts(fetched);
      }
    } catch (error) {
      console.error('Error fetching accounts:', error);
    } finally {
      hideLoadingDialog()(dispatch);
    }
  };

  const refreshKnownCities = async () => {
    if (!(await requestMiddleware(dispatch))) return;
    try {
      const res = await readAdminCities();
      const rows: ServedCityPayload[] = Array.isArray(res.data)
        ? res.data
        : res.data?.data ?? [];
      const names = rows
        .map((row) => (row?.name || '').trim())
        .filter(Boolean);
      setCityRows(rows);
      if (names.length) {
        setKnownCities(names);
        mergeRegistryCityCenters(
          rows.map((row) => ({
            name: row.name,
            slug: row.slug,
            lat: row.center_lat,
            lng: row.center_lng,
            out_of_region_miles: row.out_of_region_miles,
          })),
          { replace: true }
        );
      }
    } catch (error) {
      console.error('Error fetching served cities:', error);
    }
  };

  useEffect(() => {
    refreshAccounts();
    refreshKnownCities();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onCityChange = (city: string) => {
    if (city === NEW_CITY_OPTION) {
      setEditingCity(null);
      setShowNewCity(true);
      return;
    }
    setSelectedCity(city);
    writeRememberedCity(city, localStorage);
  };

  const onEditAliases = () => {
    if (!canEditSelectedCityAliases(selectedCity)) return;
    const row = findEditableCityRow(cityRows, selectedCity);
    setEditingCity(
      row || {
        name: selectedCity,
        aliases: [],
      }
    );
    setShowNewCity(true);
  };

  const onCityDialogClose = () => {
    setShowNewCity(false);
    setEditingCity(null);
  };

  const applyCityResult = (
    city: NewCityResult,
    selectIt: boolean,
    previousName?: string | null
  ) => {
    const prevKey = (previousName || '').trim().toLowerCase();
    const nextKey = city.name.trim().toLowerCase();
    setKnownCities((prev) => {
      const withoutOld =
        prevKey && prevKey !== nextKey
          ? prev.filter((c) => c.toLowerCase() !== prevKey)
          : prev;
      if (withoutOld.some((c) => c.toLowerCase() === nextKey)) {
        return withoutOld;
      }
      return [...withoutOld, city.name];
    });
    // Optimistic registry row so reopening Edit city shows the saved name /
    // aliases immediately (do not wait on refresh alone — LAF-162).
    setCityRows((prev) => {
      const match = (row: ServedCityPayload) => {
        if (city.id != null && row.id != null && row.id === city.id) {
          return true;
        }
        const rowName = (row.name || '').trim().toLowerCase();
        return rowName === nextKey || (Boolean(prevKey) && rowName === prevKey);
      };
      const patched: ServedCityPayload = {
        id: city.id ?? null,
        name: city.name,
        center_lat: city.center_lat ?? null,
        center_lng: city.center_lng ?? null,
        coverage_radius_miles: city.coverage_radius_miles ?? null,
        out_of_region_miles: city.out_of_region_miles ?? null,
        aliases: city.aliases || [],
        timezone: city.timezone ?? null,
      };
      const idx = prev.findIndex(match);
      if (idx < 0) return [...prev, patched];
      const next = prev.slice();
      next[idx] = { ...next[idx], ...patched };
      return next;
    });
    if (
      typeof city.center_lat === 'number' &&
      typeof city.center_lng === 'number'
    ) {
      mergeRegistryCityCenters([
        {
          name: city.name,
          lat: city.center_lat,
          lng: city.center_lng,
          out_of_region_miles: city.out_of_region_miles,
        },
      ]);
    }
    if (selectIt) {
      setSelectedCity(city.name);
      writeRememberedCity(city.name, localStorage);
    }
    void refreshKnownCities();
  };

  const onNewCityCreated = (city: NewCityResult) => {
    applyCityResult(city, true);
  };

  const onCityUpdated = (city: NewCityResult) => {
    // Follow a rename so the dropdown / Edit city… stay on the saved row.
    const previousName = editingCity?.name || '';
    const renamed =
      Boolean(previousName) &&
      previousName.trim().toLowerCase() !== city.name.trim().toLowerCase();
    const followSelection =
      renamed ||
      selectedCity.trim().toLowerCase() === previousName.trim().toLowerCase();
    if (renamed) {
      const prevKey = previousName.trim().toLowerCase();
      setAccounts((prev) =>
        prev.map((account) =>
          (account.forLocation || '').trim().toLowerCase() === prevKey
            ? { ...account, forLocation: city.name }
            : account
        )
      );
      void refreshAccounts();
    }
    applyCityResult(city, followSelection, previousName);
  };

  const cityOptions = useMemo(
    () => buildCityOptions(accounts, knownCities),
    [accounts, knownCities]
  );

  const visibleAccounts = useMemo(() => {
    let rows = filterAccountsByCity(accounts, selectedCity);
    rows = filterAccountsByKind(rows, filterKind);
    rows = filterAccountsBySearch(rows, searchQuery);
    return sortManageAccounts(rows, sortKey);
  }, [accounts, selectedCity, filterKind, searchQuery, sortKey]);

  const onTrackFlagsChange = (
    accountId: number,
    patch: {
      track_feed?: boolean | null;
      track_stories?: boolean | null;
    }
  ) => {
    setAccounts((prev) =>
      prev.map((account) =>
        account.id === accountId ? { ...account, ...patch } : account
      )
    );
  };

  const submitParsedUsernames = async (
    valid: string[],
    invalid: string[],
    emptyMessage: string
  ) => {
    setAddError(null);

    if (!canAddWithSelectedCity(selectedCity)) {
      setAddError('Pick a specific city before adding accounts.');
      return;
    }

    if (invalid.length > 0) {
      setAddError(`Invalid username(s): ${invalid.join(', ')}`);
      return;
    }
    if (valid.length === 0) {
      setAddError(emptyMessage);
      return;
    }

    const fresh = valid.filter(
      (u) => !accountExistsInCity(accounts, u, selectedCity)
    );
    if (fresh.length === 0) {
      setAddError(
        valid.length === 1
          ? `@${valid[0]} is already saved for ${selectedCity}.`
          : 'Those accounts are already saved for this city.'
      );
      return;
    }

    if (!(await requestMiddleware(dispatch))) return;
    setAdding(true);
    showLoadingDialog()(dispatch);
    try {
      await addUser({
        users: fresh.map((user) => ({
          user,
          is_personal: true,
          for_location: selectedCity,
        })),
      });
      setAddInput('');
      addInputValueRef.current = '';
      if (addInputRef.current) addInputRef.current.value = '';
      const skipped = valid.length - fresh.length;
      await refreshAccounts();
      // Auto-save stays on for CSV / Following / paste; show a dismissible
      // ActionDialog so the save is obvious (not a 2s toast).
      const { title, body } = formatAccountsAddedDialog(
        fresh.length,
        skipped,
        selectedCity
      );
      showActionDialog({
        title,
        body,
        buttons: [
          {
            type: 'submit',
            label: 'OK',
            onClick: () => {
              hideActionDialog()(dispatch);
            },
          },
        ],
      })(dispatch);
    } catch (error) {
      setAddError(`Could not add accounts: ${error}`);
    } finally {
      setAdding(false);
      hideLoadingDialog()(dispatch);
    }
  };

  const submitAdd = async () => {
    // Read the live input (ref + controlled state) so Enter and + Add both
    // see what is typed right now — no separate chip commit step.
    const typed =
      addInputRef.current?.value ?? addInputValueRef.current ?? addInput;
    const { valid, invalid } = parseAccountUsernames(typed);
    await submitParsedUsernames(
      valid,
      invalid,
      'Enter at least one Instagram username.'
    );
  };

  const importTextFromFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) {
      setAddError('No file selected or the file could not be read.');
      return;
    }
    if (!canAddWithSelectedCity(selectedCity)) {
      setAddError('Pick a specific city before adding accounts.');
      e.target.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = (event.target?.result as string) || '';
      const { valid, invalid } = parseAccountsFromImportFile(text);
      void submitParsedUsernames(
        valid,
        invalid,
        'No accounts found in the file.'
      );
      e.target.value = '';
    };
    reader.onerror = () => {
      setAddError('No file selected or the file could not be read.');
      e.target.value = '';
    };
    reader.readAsText(files[0]);
  };

  const addAccountsFromFollowingList = (
    accountsFromList: string[] | undefined
  ) => {
    const { valid, invalid } = parseAccountsFromFollowingList(accountsFromList);
    void submitParsedUsernames(
      valid,
      invalid,
      'No accounts found in the following list.'
    );
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    if (!(await requestMiddleware(dispatch))) return;
    try {
      await deleteAdminAccounts({ accounts: [String(id)] });
      setAccounts((prev) => prev.filter((a) => a.id !== id));
      setDeletionResult({ success: true, count: 1, error: null });
    } catch (error) {
      setDeletionResult({
        success: false,
        count: 0,
        error: String(error),
      });
    } finally {
      setDeleteTarget(null);
    }
  };

  const clearDeletionResult = () => {
    setDeletionResult({ success: false, count: 0, error: null });
  };

  if (!cityReady) {
    return (
      <div className="w-full flex h-full font-montserrat overflow-hidden">
        <AdminSideBar currentPage="accounts" mobileTitle="Manage Accounts" />
        <div className={adminMainPaneClass('px-4 pb-0 md:p-8 md:pb-0')}>
          {loader.isVisible ? <LoadingDialog /> : null}
        </div>
      </div>
    );
  }

  return (
    <div
      className="w-full flex h-full font-montserrat overflow-hidden"
      onClick={() => {
        setShowFilter(false);
        setShowSort(false);
      }}
    >
      <AdminSideBar currentPage="accounts" mobileTitle="Manage Accounts" />
      <div className={adminMainPaneClass('px-4 pb-0 md:p-8 md:pb-0')}>
        <nav className="hidden md:block border-b-4 border-beaming-orange">
          <div className={adminPageTitleClass('pb-3')}>Manage Accounts</div>
        </nav>

        <div className="flex-1 w-full min-w-0 overflow-y-auto pb-10 mt-4 md:mt-6 max-w-3xl">
          <ManageAccountsCitySelect
            options={cityOptions}
            value={selectedCity}
            onChange={onCityChange}
          />
          {canEditSelectedCityAliases(selectedCity) ? (
            <div className="mt-2 flex justify-end">
              <button
                type="button"
                onClick={onEditAliases}
                className="text-xs text-beaming-orange hover:underline"
              >
                Edit city…
              </button>
            </div>
          ) : null}
          <NewCityDialog
            open={showNewCity}
            onClose={onCityDialogClose}
            onCreated={onNewCityCreated}
            onUpdated={onCityUpdated}
            initialCity={editingCity}
          />

          <div className="mt-5">
            <div className="text-sm font-medium text-off-white mb-2">
              Add accounts
            </div>
            <div className="flex items-stretch gap-2">
              <input
                ref={addInputRef}
                {...igHandleInputAutofillProps('manage-accounts-ig-handle')}
                value={addInput}
                disabled={adding}
                placeholder="@handle"
                aria-label="Instagram handle"
                className="flex-1 min-w-0 rounded-xl bg-slate-black border border-stone-gray/40 px-3.5 py-2.5 text-off-white placeholder:text-stone-gray text-base md:text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => {
                  addInputValueRef.current = e.target.value;
                  setAddInput(e.target.value);
                  if (addError) setAddError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    // Flush the keystroke into the ref before submit.
                    addInputValueRef.current = (
                      e.target as HTMLInputElement
                    ).value;
                    void submitAdd();
                  }
                }}
              />
              <button
                type="button"
                disabled={adding}
                onClick={() => void submitAdd()}
                className="shrink-0 rounded-xl bg-beaming-orange text-midnight font-semibold px-4 py-2.5 disabled:opacity-50"
              >
                + Add
              </button>
            </div>
            <p className="text-xs text-stone-gray mt-2">
              Enter or paste multiple usernames.
              {!canAddWithSelectedCity(selectedCity)
                ? ' Select a city first (not All cities).'
                : ` Saving to ${selectedCity}.`}
            </p>
            <div className="mt-3 flex flex-col sm:flex-row gap-2">
              <button
                type="button"
                id="import_accounts"
                disabled={adding}
                onClick={() => {
                  if (!canAddWithSelectedCity(selectedCity)) {
                    setAddError('Pick a specific city before adding accounts.');
                    return;
                  }
                  accountsFileInputRef.current?.click();
                }}
                className="w-fit flex items-center gap-2 rounded-xl border border-beaming-orange bg-beaming-orange text-midnight font-medium px-4 py-2.5 disabled:opacity-50"
              >
                <img className="w-5" src="/images/clip.png" alt="" />
                Import Accounts from CSV
                <input
                  ref={accountsFileInputRef}
                  type="file"
                  className="hidden"
                  accept=".csv, .txt"
                  onChange={importTextFromFile}
                />
              </button>
              <button
                type="button"
                id="import_following"
                disabled={adding}
                onClick={() => {
                  if (!canAddWithSelectedCity(selectedCity)) {
                    setAddError('Pick a specific city before adding accounts.');
                    return;
                  }
                  setIsFollowingListFetchModalOpen(true);
                }}
                className="w-fit flex items-center gap-2 rounded-xl border border-beaming-orange bg-beaming-orange text-midnight font-medium px-4 py-2.5 disabled:opacity-50"
              >
                <img className="w-5" src="/images/clip.png" alt="" />
                Import Following List
              </button>
            </div>
            {addError ? (
              <p className="text-sm text-red-400 mt-2">{addError}</p>
            ) : null}
          </div>

          <div className="mt-7">
            <div className="flex items-center gap-2 mb-3 relative">
              <div className="min-w-0 flex-1 flex items-baseline gap-2">
                <span className="text-off-white font-semibold">Accounts</span>
                <span className="text-stone-gray text-sm">
                  {visibleAccounts.length}
                </span>
              </div>
              <button
                type="button"
                aria-label="Sort accounts"
                className="p-2 rounded-lg text-stone-gray hover:text-off-white hover:bg-slate-black"
                onClick={(e) => {
                  e.stopPropagation();
                  setShowFilter(false);
                  setShowSort((v) => !v);
                }}
              >
                <BiSortAlt2 className="w-5 h-5" />
              </button>
              <button
                type="button"
                aria-label="Filter accounts"
                className={
                  'p-2 rounded-lg hover:bg-slate-black ' +
                  (filterKind !== 'all'
                    ? 'text-beaming-orange'
                    : 'text-stone-gray hover:text-off-white')
                }
                onClick={(e) => {
                  e.stopPropagation();
                  setShowSort(false);
                  setShowFilter((v) => !v);
                }}
              >
                <FiFilter className="w-5 h-5" />
              </button>

              {showSort ? (
                <div
                  className="absolute right-8 top-10 z-[7] w-56 rounded-xl bg-slate-black border border-stone-gray/40 shadow-[0_12px_40px_rgba(0,0,0,0.45)] py-1"
                  onClick={(e) => e.stopPropagation()}
                >
                  {SORT_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      className={
                        'w-full text-left px-3.5 py-2.5 text-sm ' +
                        (sortKey === opt.value
                          ? 'bg-beaming-orange/15 text-beaming-orange'
                          : 'text-off-white hover:bg-midnight')
                      }
                      onClick={() => {
                        setSortKey(opt.value);
                        setShowSort(false);
                      }}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              ) : null}

              {showFilter ? (
                <div
                  className="absolute right-0 top-10 z-[7] w-40 rounded-xl bg-slate-black border border-stone-gray/40 shadow-[0_12px_40px_rgba(0,0,0,0.45)] py-1"
                  onClick={(e) => e.stopPropagation()}
                >
                  {FILTER_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      className={
                        'w-full text-left px-3.5 py-2.5 text-sm ' +
                        (filterKind === opt.value
                          ? 'bg-beaming-orange/15 text-beaming-orange'
                          : 'text-off-white hover:bg-midnight')
                      }
                      onClick={() => {
                        setFilterKind(opt.value);
                        setShowFilter(false);
                      }}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>

            <div className="relative mb-3">
              <FiSearch className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-stone-gray pointer-events-none" />
              <input
                type="search"
                value={searchQuery}
                placeholder="Search accounts"
                className="w-full rounded-xl bg-slate-black border border-stone-gray/40 pl-9 pr-3 py-2.5 text-off-white placeholder:text-stone-gray text-base md:text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>

            <div className="flex items-center text-xs text-stone-gray px-1 pb-1 gap-2">
              <span className="min-w-0 flex-1">Username</span>
              <span className="w-14 sm:w-16 text-center shrink-0">Feed</span>
              <span className="w-14 sm:w-16 text-center shrink-0">Stories</span>
              <span className="w-8 shrink-0" aria-hidden />
            </div>

            {visibleAccounts.length === 0 ? (
              <div className="text-stone-gray text-sm py-8 text-center">
                No accounts match.
              </div>
            ) : (
              <div>
                {visibleAccounts.map((account, index) => (
                  <ManageAccountsRow
                    key={account.id}
                    account={account}
                    isLast={index === visibleAccounts.length - 1}
                    onTrackFlagsChange={onTrackFlagsChange}
                    onEditDetails={setDetailsTarget}
                    onRequestDelete={setDeleteTarget}
                  />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {detailsTarget ? (
        <AccountDetailsDialog
          account={detailsTarget}
          onClose={() => setDetailsTarget(null)}
        />
      ) : null}

      {deleteTarget ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
          onClick={() => setDeleteTarget(null)}
        >
          <div
            className="w-full max-w-md rounded-2xl bg-slate-black border border-stone-gray/40 p-6 shadow-[0_16px_48px_rgba(0,0,0,0.5)]"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 className="text-off-white text-xl font-semibold">
              Delete @{deleteTarget.user}?
            </h2>
            <p className="text-sm text-stone-gray mt-3 leading-relaxed">
              This permanently deletes the account row. Because events point at
              this poster with a CASCADE foreign key,{' '}
              <span className="text-red-400 font-semibold">
                every event tied to this Instagram account will also be deleted
              </span>
              . Prefer Pause tracking (turn Feed and Stories off) if you only
              want to stop scraping.
            </p>
            <div className="flex justify-end gap-3 mt-6">
              <button
                type="button"
                className="px-4 py-2 rounded-lg text-off-white border border-stone-gray/50"
                onClick={() => setDeleteTarget(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="px-4 py-2 rounded-lg bg-red-500 text-white font-semibold"
                onClick={() => void confirmDelete()}
              >
                Delete forever
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {loader.isVisible ? <LoadingDialog /> : null}
      {actionDialog.dialog != null ? <ActionDialog /> : null}
      {deletionResult.success || deletionResult.error ? (
        <DeletionConfirmationOverlay
          itemType="Account"
          result={deletionResult}
          onClose={clearDeletionResult}
        />
      ) : null}
      {overlay?.isVisible && (
        <InfoOverlay
          message={overlay.message}
          onClose={() => dispatch({ type: HIDE_INFO_OVERLAY })}
        />
      )}
      {isFollowingListFetchModalOpen ? (
        <FollowingListFetchModal
          hide={() => setIsFollowingListFetchModalOpen(false)}
          addAccounts={addAccountsFromFollowingList}
        />
      ) : null}
    </div>
  );
};

export default Index;
