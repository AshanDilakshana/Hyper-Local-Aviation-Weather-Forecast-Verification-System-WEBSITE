import React, { useState, useEffect, useMemo } from 'react';
import axios from 'axios';
import { API_BASE } from '../../config/api';
import { PageHeading } from '../../components/pilot/PageHeading';
import {
  PlusIcon,
  Edit2Icon,
  TrashIcon,
  XIcon,
  CheckIcon,
  AlertTriangleIcon,
  MapPinIcon,
  SearchIcon,
  ChevronLeftIcon,
  ChevronRightIcon
} from 'lucide-react';

const PAGE_SIZE = 5;

interface RouteAlt {
  id: number;
  region_name: string;
  airports: string;
}

function ConfirmDialog({
  open,
  title,
  message,
  onConfirm,
  onCancel
}: {
  open: boolean;
  title: string;
  message: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/80 px-4 backdrop-blur-sm">
      <div className="w-full max-w-sm rounded-2xl border border-rose-900/60 bg-panel p-6 shadow-2xl">
        <div className="flex items-center gap-3 mb-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-rose-900/30">
            <AlertTriangleIcon className="h-5 w-5 text-rose-400" />
          </div>
          <h3 className="text-lg font-bold text-white">{title}</h3>
        </div>
        <p className="text-sm text-slate-300 mb-6">{message}</p>
        <div className="flex justify-end gap-3">
          <button onClick={onCancel} className="rounded-lg px-4 py-2 text-sm font-semibold text-slate-300 hover:bg-slate-800 transition-colors">
            Cancel
          </button>
          <button onClick={onConfirm} className="rounded-lg bg-rose-600 px-5 py-2 text-sm font-semibold text-white hover:bg-rose-500 transition-colors">
            Confirm
          </button>
        </div>
      </div>
    </div>
  );
}

export function RouteAlternatives() {
  const [routes, setRoutes] = useState<RouteAlt[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [currentPage, setCurrentPage] = useState(1);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editRoute, setEditRoute] = useState<RouteAlt | null>(null);
  const [regionName, setRegionName] = useState('');
  const [airportList, setAirportList] = useState<string[]>([]);
  const [newAirport, setNewAirport] = useState('');
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [editingValue, setEditingValue] = useState('');
  const [airportError, setAirportError] = useState('');

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<(() => void) | null>(null);
  const [confirmTitle, setConfirmTitle] = useState('');
  const [confirmMsg, setConfirmMsg] = useState('');

  const showConfirm = (title: string, msg: string, action: () => void) => {
    setConfirmTitle(title);
    setConfirmMsg(msg);
    setConfirmAction(() => action);
    setConfirmOpen(true);
  };

  const fetchRoutes = async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API_BASE}/admin/routes`);
      setRoutes(res.data);
    } catch (err) {
      console.error('Failed to fetch routes', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRoutes();
  }, []);

  const filtered = useMemo(
    () =>
      search.trim()
        ? routes.filter(
            (r) =>
              r.region_name.toLowerCase().includes(search.toLowerCase()) ||
              r.airports.toLowerCase().includes(search.toLowerCase())
          )
        : routes,
    [routes, search]
  );

  useEffect(() => {
    setCurrentPage(1);
  }, [search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const paginatedRoutes = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return filtered.slice(start, start + PAGE_SIZE);
  }, [filtered, safePage]);

  const startIdx = filtered.length === 0 ? 0 : (safePage - 1) * PAGE_SIZE + 1;
  const endIdx = Math.min(safePage * PAGE_SIZE, filtered.length);

  const pageNumbers = useMemo(() => {
    const pages: (number | 'ellipsis')[] = [];
    if (totalPages <= 7) {
      for (let i = 1; i <= totalPages; i++) pages.push(i);
    } else {
      pages.push(1);
      if (safePage > 3) pages.push('ellipsis');
      const start = Math.max(2, safePage - 1);
      const end = Math.min(totalPages - 1, safePage + 1);
      for (let i = start; i <= end; i++) pages.push(i);
      if (safePage < totalPages - 2) pages.push('ellipsis');
      pages.push(totalPages);
    }
    return pages;
  }, [safePage, totalPages]);

  const parseAirports = (raw: string): string[] => {
    const seen = new Set<string>();
    const result: string[] = [];
    for (const token of raw.split(/[,\s]+/)) {
      const code = token.trim().toUpperCase();
      if (code && !seen.has(code)) {
        seen.add(code);
        result.push(code);
      }
    }
    return result;
  };

  const closeModal = () => {
    setIsModalOpen(false);
    setEditRoute(null);
    setNewAirport('');
    setEditingIndex(null);
    setEditingValue('');
    setAirportError('');
  };

  const openModal = (route: RouteAlt | null = null) => {
    if (route) {
      setEditRoute(route);
      setRegionName(route.region_name);
      setAirportList(parseAirports(route.airports));
    } else {
      setEditRoute(null);
      setRegionName('');
      setAirportList([]);
    }
    setNewAirport('');
    setEditingIndex(null);
    setEditingValue('');
    setAirportError('');
    setIsModalOpen(true);
  };

  const handleAddAirport = () => {
    const tokens = parseAirports(newAirport);
    if (tokens.length === 0) return;

    const existing = new Set(airportList);
    const added: string[] = [];
    const duplicates: string[] = [];

    for (const code of tokens) {
      if (existing.has(code)) {
        duplicates.push(code);
      } else {
        existing.add(code);
        added.push(code);
      }
    }

    if (added.length > 0) {
      setAirportList((prev) => [...prev, ...added]);
    }
    setNewAirport('');
    setAirportError(
      duplicates.length > 0
        ? `Already in list: ${duplicates.join(', ')}`
        : ''
    );
  };

  const handleRemoveAirport = (index: number) => {
    setAirportList((prev) => prev.filter((_, idx) => idx !== index));
    if (editingIndex === index) {
      setEditingIndex(null);
      setEditingValue('');
    } else if (editingIndex !== null && editingIndex > index) {
      setEditingIndex(editingIndex - 1);
    }
    setAirportError('');
  };

  const startEditAirport = (index: number) => {
    setEditingIndex(index);
    setEditingValue(airportList[index]);
    setAirportError('');
  };

  const commitEditAirport = () => {
    if (editingIndex === null) return;
    const cleaned = editingValue.trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (!cleaned) {
      handleRemoveAirport(editingIndex);
      return;
    }
    const duplicateIdx = airportList.findIndex(
      (code, idx) => code === cleaned && idx !== editingIndex
    );
    if (duplicateIdx !== -1) {
      setAirportError(`"${cleaned}" is already in this region.`);
      return;
    }
    setAirportList((prev) =>
      prev.map((code, idx) => (idx === editingIndex ? cleaned : code))
    );
    setEditingIndex(null);
    setEditingValue('');
    setAirportError('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    let finalList = [...airportList];

    if (editingIndex !== null) {
      const cleaned = editingValue.trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
      if (cleaned && !finalList.some((c, i) => c === cleaned && i !== editingIndex)) {
        finalList[editingIndex] = cleaned;
      }
    }

    if (newAirport.trim()) {
      const pending = parseAirports(newAirport);
      const existing = new Set(finalList);
      for (const code of pending) {
        if (!existing.has(code)) {
          existing.add(code);
          finalList.push(code);
        }
      }
    }

    if (finalList.length === 0) {
      setAirportError('Please add at least one airport ICAO code.');
      return;
    }

    const payload = {
      region_name: regionName.trim(),
      airports: finalList.join(', ')
    };

    try {
      if (editRoute) {
        await axios.put(`${API_BASE}/admin/routes/${editRoute.id}`, payload);
      } else {
        await axios.post(`${API_BASE}/admin/routes`, payload);
      }
      closeModal();
      fetchRoutes();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Error saving route.');
    }
  };

  const handleDelete = (route: RouteAlt) => {
    showConfirm(
      'Delete Route Region',
      `Are you sure you want to delete "${route.region_name}"? This will remove all associated airports.`,
      async () => {
        try {
          await axios.delete(`${API_BASE}/admin/routes/${route.id}`);
          fetchRoutes();
        } catch (err: any) {
          alert(err.response?.data?.detail || 'Failed to delete route.');
        }
      }
    );
  };

  return (
    <div className="w-full space-y-6">
      <PageHeading
        eyebrow="Admin Portal"
        title="Route Alternatives"
        description="Manage route regions and alternative ICAO aerodromes for TAF bulletins and weather rerouting."
      />

      <div className="flex flex-col sm:flex-row gap-4 items-center justify-between">
        <div className="relative w-full sm:w-80">
          <SearchIcon className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            placeholder="Search regions or airports..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full rounded-lg border border-line bg-ink pl-10 pr-4 py-2.5 text-sm text-slate-200 outline-none transition-colors focus:border-accent placeholder:text-slate-500"
          />
        </div>
        <button
          onClick={() => openModal()}
          className="flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-sky-500"
        >
          <PlusIcon className="h-4 w-4" /> Add Region
        </button>
      </div>

      <p className="text-xs text-slate-500">
        Showing {startIdx}–{endIdx} of {filtered.length} route regions
        {filtered.length !== routes.length ? ` (filtered from ${routes.length})` : ''}
      </p>

      <section className="rounded-xl border border-line bg-panel p-5">
        {loading ? (
          <p className="py-10 text-center text-sm text-slate-400">Loading routes...</p>
        ) : filtered.length === 0 ? (
          <p className="py-10 text-center text-sm text-slate-400">
            {routes.length === 0 ? 'No route regions found. Add one to get started.' : 'No routes match your search.'}
          </p>
        ) : (
          <>
            <div className="space-y-3">
              {paginatedRoutes.map((route) => (
                <div key={route.id} className="flex items-start justify-between rounded-lg border border-line/50 bg-ink/50 p-4 transition-colors hover:bg-inset">
                  <div className="flex items-start gap-3">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-violet-100 border border-violet-300 dark:bg-violet-900/30 dark:border-violet-800/50 mt-0.5">
                      <MapPinIcon className="h-4 w-4 text-violet-700 dark:text-violet-400" />
                    </div>
                    <div>
                      <p className="text-sm font-bold text-white">{route.region_name}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {route.airports
                          .split(/[,\s]+/)
                          .map((a) => a.trim())
                          .filter(Boolean)
                          .map((airport) => (
                            <span
                              key={airport}
                              className="rounded px-2.5 py-0.5 text-xs font-mono font-semibold bg-sky-100 text-sky-700 border border-sky-300 dark:bg-slate-800 dark:text-sky-300 dark:border-slate-700"
                            >
                              {airport}
                            </span>
                          ))}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0 ml-4">
                    <button
                      onClick={() => openModal(route)}
                      className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-sky-400 transition-colors"
                      title="Edit"
                    >
                      <Edit2Icon className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() => handleDelete(route)}
                      className="rounded p-1.5 text-slate-400 hover:bg-rose-900/50 hover:text-rose-400 transition-colors"
                      title="Delete"
                    >
                      <TrashIcon className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {totalPages > 1 && (
              <div className="mt-4 flex flex-col sm:flex-row items-center justify-between gap-3 border-t border-line/60 pt-4">
                <p className="text-xs text-slate-400">
                  Page <span className="font-semibold text-white">{safePage}</span> of{' '}
                  <span className="font-semibold text-white">{totalPages}</span>
                </p>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                    disabled={safePage === 1}
                    className="inline-flex items-center gap-1 rounded-lg border border-line bg-ink px-3 py-1.5 text-xs font-semibold text-slate-200 transition-colors hover:border-accent hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeftIcon className="h-3.5 w-3.5" />
                    Previous
                  </button>
                  {pageNumbers.map((item, idx) =>
                    item === 'ellipsis' ? (
                      <span key={`ellipsis-${idx}`} className="px-1.5 text-xs text-slate-500">
                        …
                      </span>
                    ) : (
                      <button
                        key={item}
                        type="button"
                        onClick={() => setCurrentPage(item)}
                        className={`min-w-[30px] rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                          item === safePage
                            ? 'bg-accent text-slate-900'
                            : 'border border-line bg-ink text-slate-300 hover:border-accent hover:text-white'
                        }`}
                      >
                        {item}
                      </button>
                    )
                  )}
                  <button
                    type="button"
                    onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                    disabled={safePage === totalPages}
                    className="inline-flex items-center gap-1 rounded-lg border border-line bg-ink px-3 py-1.5 text-xs font-semibold text-slate-200 transition-colors hover:border-accent hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Next
                    <ChevronRightIcon className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </section>

      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 px-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl border border-line bg-panel p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-5">
              <h3 className="text-xl font-bold text-white">{editRoute ? 'Edit Route Region' : 'Add New Region'}</h3>
              <button
                type="button"
                onClick={closeModal}
                className="text-slate-400 hover:text-white transition-colors"
              >
                <XIcon className="h-5 w-5" />
              </button>
            </div>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-400 mb-1">Region Name (e.g. South East Asia)</label>
                <input
                  required
                  type="text"
                  value={regionName}
                  onChange={(e) => setRegionName(e.target.value)}
                  className="w-full rounded-lg border border-line bg-ink px-4 py-2.5 text-sm text-slate-200 outline-none transition-colors focus:border-accent"
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="block text-xs font-semibold text-slate-400">
                    Airport ICAO Codes ({airportList.length})
                  </label>
                  <span className="text-[11px] text-slate-500">Click a code to edit · × to remove</span>
                </div>

                <div className="flex gap-2">
                  <input
                    type="text"
                    value={newAirport}
                    onChange={(e) => {
                      setNewAirport(e.target.value.toUpperCase());
                      if (airportError) setAirportError('');
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ',') {
                        e.preventDefault();
                        handleAddAirport();
                      }
                    }}
                    placeholder="Add ICAO code (e.g. WSSS or WSSS, VTBS)"
                    className="flex-1 rounded-lg border border-line bg-ink px-3.5 py-2 text-sm font-mono uppercase text-slate-200 outline-none transition-colors focus:border-accent placeholder:normal-case placeholder:font-sans placeholder:text-slate-500"
                  />
                  <button
                    type="button"
                    onClick={handleAddAirport}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-inset px-3.5 py-2 text-xs font-semibold text-slate-200 transition-colors hover:border-accent hover:text-white"
                  >
                    <PlusIcon className="h-3.5 w-3.5" />
                    Add
                  </button>
                </div>

                {airportError && (
                  <p className="mt-1.5 text-xs text-amber-600 dark:text-amber-300">{airportError}</p>
                )}

                <div className="mt-3 max-h-52 overflow-y-auto rounded-lg border border-line bg-ink p-3">
                  {airportList.length === 0 ? (
                    <p className="py-4 text-center text-xs text-slate-500">
                      No airports added yet. Type an ICAO code above and press Enter or Add.
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {airportList.map((code, idx) =>
                        editingIndex === idx ? (
                          <div
                            key={`edit-${idx}`}
                            className="inline-flex items-center gap-1 rounded-md border border-accent bg-panel px-1.5 py-0.5"
                          >
                            <input
                              autoFocus
                              type="text"
                              value={editingValue}
                              onChange={(e) => setEditingValue(e.target.value.toUpperCase())}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') {
                                  e.preventDefault();
                                  commitEditAirport();
                                } else if (e.key === 'Escape') {
                                  setEditingIndex(null);
                                  setEditingValue('');
                                }
                              }}
                              onBlur={commitEditAirport}
                              className="w-16 bg-transparent font-mono text-xs font-semibold uppercase text-white outline-none"
                            />
                            <button
                              type="button"
                              onMouseDown={(e) => {
                                e.preventDefault();
                                commitEditAirport();
                              }}
                              className="text-emerald-600 dark:text-emerald-400 hover:opacity-80"
                              title="Save code"
                            >
                              <CheckIcon className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        ) : (
                          <span
                            key={`${code}-${idx}`}
                            className="inline-flex items-center gap-1.5 rounded-md border border-sky-300 bg-sky-100 pl-2.5 pr-1.5 py-1 text-xs font-mono font-semibold text-sky-700 dark:border-slate-700 dark:bg-slate-800 dark:text-sky-300"
                          >
                            <button
                              type="button"
                              onClick={() => startEditAirport(idx)}
                              className="hover:underline focus:outline-none"
                              title="Click to edit this airport code"
                            >
                              {code}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRemoveAirport(idx)}
                              className="rounded p-0.5 text-sky-600 hover:bg-rose-500/20 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-400 transition-colors"
                              title={`Remove ${code}`}
                            >
                              <XIcon className="h-3 w-3" />
                            </button>
                          </span>
                        )
                      )}
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-6 flex justify-end gap-3 border-t border-line pt-4">
                <button
                  type="button"
                  onClick={closeModal}
                  className="rounded-lg px-4 py-2 text-sm font-semibold text-slate-300 hover:bg-slate-800 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="flex items-center gap-2 rounded-lg bg-accent px-5 py-2 text-sm font-semibold text-white hover:bg-sky-500 transition-colors"
                >
                  <CheckIcon className="h-4 w-4" /> Save
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title={confirmTitle}
        message={confirmMsg}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => {
          confirmAction?.();
          setConfirmOpen(false);
        }}
      />
    </div>
  );
}
