import React, { useEffect, useState } from 'react';
import { Account } from '../../interface/objects/simpleObject';
import {
  AccountDetail,
  DetailFieldOption,
  DetailFieldName,
  DetailMode,
} from '../../interface/adminInterface';
import { FiTrash2, FiPlus, FiChevronDown, FiChevronUp } from 'react-icons/fi';
import {
  createAccountDetail,
  deleteAccountDetail,
  readAccountDetails,
  readDetailFields,
  requestMiddleware,
  updateAccountDetail,
} from '../../services/lib/admin';
import { useStore } from '../../store/store';

const FIELD_LABELS: Record<string, string> = {
  venue_name: 'Venue Name',
  venue_city: 'City',
  venue_state: 'State',
  venue_country: 'Country',
  venue_address: 'Address',
  name: 'Event Name',
  artist: 'Artist',
  price: 'Price',
  age_barrier: 'Age Barrier',
  ticket_link: 'Ticket Link',
  forLocation: 'For Location',
  genres: 'Genres',
  offering: 'Offerings',
};

export function normalizeAccountDetail(
  raw: any,
  fallbackAccountId?: number
): AccountDetail | null {
  if (!raw || typeof raw !== 'object') return null;

  // API sometimes uses `account_id` instead of `account`
  const account =
    typeof raw.account === 'number'
      ? raw.account
      : typeof raw.account_id === 'number'
        ? raw.account_id
        : typeof fallbackAccountId === 'number'
          ? fallbackAccountId
          : null;

  if (account === null) return null;
  if (typeof raw.id !== 'number') return null;

  return {
    ...(raw as AccountDetail),
    account,
  };
}

interface AddDetailFormProps {
  accountId: number;
  existingFieldNames: string[];
  fieldOptions: DetailFieldOption[];
  onSaved: (detail: AccountDetail) => void;
  onCancel: () => void;
}

function AddDetailForm({
  accountId,
  existingFieldNames,
  fieldOptions,
  onSaved,
  onCancel,
}: AddDetailFormProps) {
  const availableFields = fieldOptions.filter(
    (f) => !existingFieldNames.includes(f.value)
  );

  const [fieldName, setFieldName] = useState<DetailFieldName | ''>(
    availableFields.length > 0 ? availableFields[0].value : ''
  );
  const [value, setValue] = useState('');
  const [mode, setMode] = useState<DetailMode>('fallback');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const handleSave = async () => {
    if (!fieldName) {
      setError('Please select a field.');
      return;
    }
    if (!value.trim()) {
      setError('Value cannot be empty.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const res = await createAccountDetail({
        account_id: accountId,
        field_name: fieldName as DetailFieldName,
        value: value.trim(),
        mode,
      });
      if (res.status === 200 || res.status === 201) {
        const rawDetail = res.data?.data ?? res.data;
        const normalized = normalizeAccountDetail(rawDetail, accountId);
        if (normalized) {
          onSaved(normalized);
        } else {
          setError('Saved, but response was unexpected. Please refresh.');
        }
      } else {
        setError('Failed to save. Please try again.');
      }
    } catch (e) {
      setError('An error occurred. Please try again.');
    } finally {
      setSaving(false);
    }
  };

  if (availableFields.length === 0) {
    return (
      <div className="text-sm text-stone-gray py-2 px-3">
        All fields have been configured for this account.
      </div>
    );
  }

  return (
    <div className="bg-slate-black rounded-xl p-4 mt-2 flex flex-col gap-3">
      <div className="flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1">
          <label className="text-xs text-stone-gray uppercase tracking-wide">Field</label>
          <select
            className="!bg-white !text-black rounded-lg px-3 py-2 text-sm outline-none !border !border-stone-gray/40 focus:!border-beaming-orange"
            value={fieldName}
            onChange={(e) => setFieldName(e.target.value as DetailFieldName)}
          >
            {availableFields.map((f) => (
              <option key={f.value} value={f.value} className="bg-white text-black">
                {f.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 flex-1 min-w-[160px]">
          <label className="text-xs text-stone-gray uppercase tracking-wide">Value</label>
          <input
            className="!bg-white !text-black placeholder:!text-stone-gray caret:!text-black rounded-lg px-3 py-2 text-sm outline-none !border !border-stone-gray/40 focus:!border-beaming-orange w-full"
            placeholder="Enter value…"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-xs text-stone-gray uppercase tracking-wide">Mode</label>
          <div className="flex rounded-lg overflow-hidden border border-stone-gray/50 text-sm bg-midnight">
            <button
              type="button"
              onClick={() => setMode('fallback')}
              aria-pressed={mode === 'fallback'}
              className={`px-3 py-2 transition-colors focus:outline-none ${
                mode === 'fallback'
                  ? '!bg-beaming-orange !text-midnight font-semibold ring-2 ring-inset ring-beaming-orange'
                  : '!bg-transparent !text-off-white hover:!bg-slate-black'
              }`}
            >
              Fallback
            </button>
            <button
              type="button"
              onClick={() => setMode('enforce')}
              aria-pressed={mode === 'enforce'}
              className={`px-3 py-2 transition-colors focus:outline-none ${
                mode === 'enforce'
                  ? '!bg-beaming-orange !text-midnight font-semibold ring-2 ring-inset ring-beaming-orange'
                  : '!bg-transparent !text-off-white hover:!bg-slate-black'
              }`}
            >
              Enforce
            </button>
          </div>
        </div>

        <div className="flex gap-2">
          <button
            onClick={handleSave}
            disabled={saving}
            className="px-4 py-2 bg-beaming-orange text-black font-semibold rounded-lg text-sm hover:brightness-90 disabled:opacity-50 transition-all"
          >
            {saving ? 'Saving…' : 'Save'}
          </button>
          <button
            onClick={onCancel}
            className="px-4 py-2 bg-charcoal-gray text-white rounded-lg text-sm hover:bg-gunmetal-gray transition-all"
          >
            Cancel
          </button>
        </div>
      </div>
      {error && <p className="text-muted-red text-xs">{error}</p>}
      <p className="text-xs text-stone-gray">
        <span className="text-ocean-blue font-medium">Fallback</span>: used only when AI extracts nothing.&nbsp;&nbsp;
        <span className="text-beaming-orange font-medium">Enforce</span>: always overwrites the AI value.
      </p>
    </div>
  );
}

interface DetailRowProps {
  detail: AccountDetail;
  fieldOptions: DetailFieldOption[];
  onUpdated: (updated: AccountDetail) => void;
  onDeleted: (id: number) => void;
  layout?: 'table' | 'stack';
}

function DetailRow({
  detail,
  fieldOptions,
  onUpdated,
  onDeleted,
  layout = 'table',
}: DetailRowProps) {
  const [editing, setEditing] = useState(false);
  const [editValue, setEditValue] = useState(detail.value);
  const [editMode, setEditMode] = useState<DetailMode>(detail.mode);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const fieldLabel =
    fieldOptions.find((f) => f.value === detail.field_name)?.label ||
    FIELD_LABELS[detail.field_name] ||
    detail.field_name;

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await updateAccountDetail({
        id: detail.id,
        value: editValue.trim(),
        mode: editMode,
      });
      if (res.status === 200) {
        // PUT returns the detail object itself; some wrappers nest it under
        // data. Reading only res.data.data left the old value on screen.
        onUpdated(res.data?.data ?? res.data);
        setEditing(false);
      }
    } catch (e) {
      console.error('Failed to update detail', e);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!confirm(`Delete the "${fieldLabel}" detail?`)) return;
    setDeleting(true);
    try {
      await deleteAccountDetail({ id: detail.id });
      onDeleted(detail.id);
    } catch (e) {
      console.error('Failed to delete detail', e);
    } finally {
      setDeleting(false);
    }
  };

  const valueField = editing ? (
    <input
      className="!bg-white !text-black placeholder:!text-stone-gray caret:!text-black rounded px-2 py-1 text-sm w-full outline-none !border !border-stone-gray/40 focus:!border-beaming-orange"
      value={editValue}
      onChange={(e) => setEditValue(e.target.value)}
    />
  ) : (
    <span
      className="text-sm text-white cursor-pointer hover:text-beaming-orange"
      onClick={() => setEditing(true)}
    >
      {detail.value}
    </span>
  );

  const modeField = editing ? (
    <div className="flex rounded overflow-hidden border border-stone-gray/50 text-xs w-fit bg-midnight">
      <button
        type="button"
        onClick={() => setEditMode('fallback')}
        aria-pressed={editMode === 'fallback'}
        className={`px-3 py-1 transition-colors focus:outline-none ${
          editMode === 'fallback'
            ? '!bg-beaming-orange !text-midnight font-semibold ring-2 ring-inset ring-beaming-orange'
            : '!bg-transparent !text-off-white hover:!bg-slate-black'
        }`}
      >
        Fallback
      </button>
      <button
        type="button"
        onClick={() => setEditMode('enforce')}
        aria-pressed={editMode === 'enforce'}
        className={`px-3 py-1 transition-colors focus:outline-none ${
          editMode === 'enforce'
            ? '!bg-beaming-orange !text-midnight font-semibold ring-2 ring-inset ring-beaming-orange'
            : '!bg-transparent !text-off-white hover:!bg-slate-black'
        }`}
      >
        Enforce
      </button>
    </div>
  ) : (
    <span
      className={`text-xs font-semibold px-2 py-1 rounded cursor-pointer ${
        detail.mode === 'enforce'
          ? 'bg-beaming-orange/20 text-beaming-orange'
          : 'bg-ocean-blue/20 text-ocean-blue'
      }`}
      onClick={() => setEditing(true)}
    >
      {detail.mode === 'enforce' ? 'Enforce' : 'Fallback'}
    </span>
  );

  const actionField = (
    <div className="flex gap-2 items-center">
      {editing ? (
        <>
          <button
            onClick={handleSave}
            disabled={saving}
            className="text-xs px-3 py-1 bg-beaming-orange text-black font-semibold rounded hover:brightness-90 disabled:opacity-50"
          >
            {saving ? '…' : 'Save'}
          </button>
          <button
            onClick={() => {
              setEditing(false);
              setEditValue(detail.value);
              setEditMode(detail.mode);
            }}
            className="text-xs px-3 py-1 bg-charcoal-gray text-white rounded hover:bg-gunmetal-gray"
          >
            Cancel
          </button>
        </>
      ) : (
        <button
          onClick={handleDelete}
          disabled={deleting}
          className="text-muted-red hover:text-solid-red disabled:opacity-40 transition-colors"
          title="Delete"
        >
          <FiTrash2 size={16} />
        </button>
      )}
    </div>
  );

  if (layout === 'stack') {
    return (
      <div className="border-t border-stone-gray/40 py-3 flex flex-col gap-2">
        <div className="text-sm text-off-white font-medium">{fieldLabel}</div>
        <div>{valueField}</div>
        <div className="flex items-center justify-between gap-3">
          {modeField}
          {actionField}
        </div>
      </div>
    );
  }

  return (
    <tr className="border-t border-stone-gray/40 hover:bg-slate-black/40 transition-colors">
      <td className="py-3 px-4 text-sm text-off-white">{fieldLabel}</td>
      <td className="py-3 px-4">{valueField}</td>
      <td className="py-3 px-4">{modeField}</td>
      <td className="py-3 px-4">{actionField}</td>
    </tr>
  );
}

interface AccountDetailsEditorProps {
  account: Account;
  details: AccountDetail[];
  fieldOptions: DetailFieldOption[];
  onDetailCreated: (detail: AccountDetail) => void;
  onDetailUpdated: (detail: AccountDetail) => void;
  onDetailDeleted: (id: number) => void;
}

/** Table + add form for one account. Used by the Details page cards and the
 *  Accounts … menu editor. 2026-12-12: owner asked to open this from Accounts
 *  without putting the form in the dropdown. */
export function AccountDetailsEditor({
  account,
  details,
  fieldOptions,
  onDetailCreated,
  onDetailUpdated,
  onDetailDeleted,
}: AccountDetailsEditorProps) {
  const [showAddForm, setShowAddForm] = useState(false);
  const existingFieldNames = details.map((d) => d.field_name);

  return (
    <div>
      {details.length > 0 ? (
        <>
          <div className="sm:hidden mb-3">
            {details.map((d) => (
              <DetailRow
                key={`stack-${d.id}`}
                detail={d}
                fieldOptions={fieldOptions}
                onUpdated={onDetailUpdated}
                onDeleted={onDetailDeleted}
                layout="stack"
              />
            ))}
          </div>
          <div className="hidden sm:block">
            <table className="w-full text-left mb-3">
              <thead>
                <tr className="text-xs text-stone-gray uppercase tracking-wide">
                  <th className="py-2 px-4 w-1/4">Field</th>
                  <th className="py-2 px-4">Value</th>
                  <th className="py-2 px-4 w-32">Mode</th>
                  <th className="py-2 px-4 w-24">Actions</th>
                </tr>
              </thead>
              <tbody>
                {details.map((d) => (
                  <DetailRow
                    key={d.id}
                    detail={d}
                    fieldOptions={fieldOptions}
                    onUpdated={onDetailUpdated}
                    onDeleted={onDetailDeleted}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <p className="text-sm text-stone-gray mb-3">No details configured yet.</p>
      )}

      {showAddForm ? (
        <AddDetailForm
          accountId={account.id}
          existingFieldNames={existingFieldNames}
          fieldOptions={fieldOptions}
          onSaved={(detail) => {
            onDetailCreated(detail);
            setShowAddForm(false);
          }}
          onCancel={() => setShowAddForm(false)}
        />
      ) : (
        <button
          onClick={(e) => {
            e.stopPropagation();
            setShowAddForm(true);
          }}
          className="flex items-center gap-2 text-sm text-beaming-orange hover:brightness-90 transition-all mt-1"
        >
          <FiPlus size={16} />
          Add detail
        </button>
      )}
    </div>
  );
}

interface AccountDetailCardProps {
  account: Account;
  details: AccountDetail[];
  fieldOptions: DetailFieldOption[];
  onDetailCreated: (detail: AccountDetail) => void;
  onDetailUpdated: (detail: AccountDetail) => void;
  onDetailDeleted: (id: number) => void;
}

export function AccountDetailCard({
  account,
  details,
  fieldOptions,
  onDetailCreated,
  onDetailUpdated,
  onDetailDeleted,
}: AccountDetailCardProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="rounded-xl overflow-hidden border border-stone-gray/40 bg-midnight">
      <div
        className="flex items-center justify-between px-5 py-4 cursor-pointer hover:bg-slate-black transition-colors"
        onClick={() => setExpanded((v) => !v)}
      >
        <div className="flex items-center gap-3">
          <span className="font-semibold text-white">@{account.user}</span>
          {account.forLocation && (
            <span className="text-xs bg-charcoal-gray text-stone-gray px-2 py-0.5 rounded">
              {account.forLocation}
            </span>
          )}
          {details.length > 0 && (
            <span className="text-xs bg-beaming-orange/20 text-beaming-orange px-2 py-0.5 rounded font-medium">
              {details.length} detail{details.length !== 1 ? 's' : ''}
            </span>
          )}
        </div>
        <div className="text-stone-gray">
          {expanded ? <FiChevronUp size={18} /> : <FiChevronDown size={18} />}
        </div>
      </div>

      {expanded && (
        <div className="px-5 pb-5">
          <AccountDetailsEditor
            account={account}
            details={details}
            fieldOptions={fieldOptions}
            onDetailCreated={onDetailCreated}
            onDetailUpdated={onDetailUpdated}
            onDetailDeleted={onDetailDeleted}
          />
        </div>
      )}
    </div>
  );
}

interface AccountDetailsDialogProps {
  account: Account;
  onClose: () => void;
}

export function AccountDetailsDialog({
  account,
  onClose,
}: AccountDetailsDialogProps) {
  const [, dispatch] = useStore();
  const [details, setDetails] = useState<AccountDetail[]>([]);
  const [fieldOptions, setFieldOptions] = useState<DetailFieldOption[]>([]);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      if (!(await requestMiddleware(dispatch))) {
        if (!cancelled) {
          setLoadError('Please sign in again.');
          setLoading(false);
        }
        return;
      }

      let timedOut = false;
      const watchdog = window.setTimeout(() => {
        timedOut = true;
        if (!cancelled) {
          setLoadError('Request timed out. Please refresh (or check the API).');
          setLoading(false);
        }
      }, 45000);

      try {
        const [detailsRes, fieldsRes] = await Promise.all([
          readAccountDetails(account.id),
          readDetailFields(),
        ]);
        if (cancelled || timedOut) return;

        if (detailsRes.status === 200) {
          const detailsData = (detailsRes.data?.data ?? detailsRes.data) as unknown;
          const detailsArr = Array.isArray(detailsData) ? detailsData : [];
          setDetails(
            detailsArr
              .map((d) => normalizeAccountDetail(d, account.id))
              .filter((d): d is AccountDetail => !!d)
              .filter((d) => d.account === account.id)
          );
        }
        if (fieldsRes.status === 200) {
          const fieldsData = (fieldsRes.data?.data ?? fieldsRes.data) as unknown;
          setFieldOptions(
            Array.isArray(fieldsData) ? (fieldsData as DetailFieldOption[]) : []
          );
        }
      } catch (e) {
        console.error('Error loading account details:', e);
        if (!cancelled) setLoadError('Failed to load details. Please try again.');
      } finally {
        window.clearTimeout(watchdog);
        if (!timedOut && !cancelled) setLoading(false);
      }
    };

    void load();
    return () => {
      cancelled = true;
    };
  }, [account.id, dispatch]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleDetailCreated = (detail: AccountDetail) => {
    const normalized = normalizeAccountDetail(detail, account.id);
    if (!normalized) return;
    setDetails((prev) => [...prev, normalized]);
  };

  const handleDetailUpdated = (updated: AccountDetail) => {
    const raw =
      updated && typeof updated === 'object' && 'data' in (updated as any)
        ? (updated as any).data ?? updated
        : updated;
    const normalized = normalizeAccountDetail(raw, account.id);
    if (!normalized) return;
    setDetails((prev) => prev.map((d) => (d.id === normalized.id ? normalized : d)));
  };

  const handleDetailDeleted = (id: number) => {
    setDetails((prev) => prev.filter((d) => d.id !== id));
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-2xl bg-slate-black border border-stone-gray/40 p-5 sm:p-6 shadow-[0_16px_48px_rgba(0,0,0,0.5)]"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="account-details-dialog-title"
      >
        <div className="flex items-start justify-between gap-3 mb-4">
          <div className="min-w-0">
            <h2
              id="account-details-dialog-title"
              className="text-off-white text-xl font-semibold break-words"
            >
              Edit details for @{account.user}
            </h2>
            {account.forLocation ? (
              <p className="text-xs text-stone-gray mt-1">{account.forLocation}</p>
            ) : null}
          </div>
          <button
            type="button"
            className="shrink-0 px-3 py-1.5 rounded-lg text-off-white border border-stone-gray/50"
            onClick={onClose}
          >
            Close
          </button>
        </div>

        <p className="text-sm text-stone-gray mb-4">
          Store field overrides for this account.{' '}
          <span className="text-beaming-orange font-medium">Enforce</span> always
          overwrites what the AI extracts.{' '}
          <span className="text-ocean-blue font-medium">Fallback</span> is only used
          when the AI returns nothing for that field.
        </p>

        {loadError ? (
          <div className="bg-muted-red/20 border border-muted-red rounded-lg px-4 py-3 text-muted-red text-sm mb-4">
            {loadError}
          </div>
        ) : null}

        {loading && !loadError ? (
          <p className="text-sm text-stone-gray">Loading details…</p>
        ) : (
          <AccountDetailsEditor
            account={account}
            details={details}
            fieldOptions={fieldOptions}
            onDetailCreated={handleDetailCreated}
            onDetailUpdated={handleDetailUpdated}
            onDetailDeleted={handleDetailDeleted}
          />
        )}
      </div>
    </div>
  );
}
