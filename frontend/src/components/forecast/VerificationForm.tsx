import React, { useState, useEffect, useRef } from 'react';
import { CalendarIcon, ClockIcon, CheckCircle2Icon, UploadIcon, Loader2 } from 'lucide-react';
import axios from 'axios';
import { API_BASE } from '../../config/api';
import { UploadPreviewModal } from './UploadPreviewModal';

type FieldState = {
  temperature: string;
  dewPoint: string;
  windSpeed: string;
  windDirection: string;
  humidity: string;
  cloudBase: string;
  visibility: string;
  pressure: string;
  remarks: string;
  targetTime: string;
  observedTime: string;
};

const formatToUtcDatetime = (d: Date) => {
  const pad = (n: number) => n.toString().padStart(2, '0');
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
};

const makeInitialState = (): FieldState => {
  const now = new Date();
  const initialTarget = new Date(now.getTime() + 3 * 60 * 60 * 1000);
  return {
    temperature: '',
    dewPoint: '',
    windSpeed: '',
    windDirection: '',
    humidity: '',
    cloudBase: '',
    visibility: '',
    pressure: '',
    remarks: '',
    targetTime: formatToUtcDatetime(initialTarget),
    observedTime: formatToUtcDatetime(now)
  };
};

const numericFields: { key: keyof FieldState; label: string; suffix: string; placeholder: string }[] = [
  { key: 'temperature', label: 'Temperature', suffix: '°C', placeholder: '29.0' },
  { key: 'dewPoint', label: 'Dew point', suffix: '°C', placeholder: '24.0' },
  { key: 'windSpeed', label: 'Wind speed', suffix: 'kt', placeholder: '12' },
  { key: 'windDirection', label: 'Wind direction', suffix: '°', placeholder: '240' },
  { key: 'humidity', label: 'Humidity', suffix: '% RH', placeholder: '78' },
  { key: 'cloudBase', label: 'Clouds', suffix: '', placeholder: 'SCT025' },
  { key: 'visibility', label: 'Visibility', suffix: 'km', placeholder: '10' },
  { key: 'pressure', label: 'Pressure (QNH)', suffix: 'hPa', placeholder: '1010' }
];

export function VerificationForm({
  onSaveSuccess,
  editData,
  prefillMetar
}: {
  onSaveSuccess?: () => void;
  editData?: any;
  prefillMetar?: any;
}) {
  const [fields, setFields] = useState<FieldState>(makeInitialState);
  const [saving, setSaving] = useState(false);
  const [successMessage, setSuccessMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [blockTimer, setBlockTimer] = useState(0);
  const [parsedRecords, setParsedRecords] = useState<any[]>([]);
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await axios.post(`${API_BASE}/forecasts/upload-csv`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });
      setParsedRecords(res.data.records);
      setShowUploadModal(true);
    } catch (err: any) {
      setErrorMessage('Error parsing file: ' + (err.response?.data?.detail || err.message));
      setTimeout(() => setErrorMessage(''), 8000);
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  useEffect(() => {
    if (blockTimer > 0) {
      const timer = setTimeout(() => setBlockTimer(blockTimer - 1), 1000);
      return () => clearTimeout(timer);
    }
  }, [blockTimer]);

  useEffect(() => {
    if (editData) {
      setFields({
        ...makeInitialState(),
        targetTime: editData.target_time ? editData.target_time.substring(0, 16) : makeInitialState().targetTime,
        temperature: editData.dry_temp_c?.toString() || '',
        dewPoint: editData.dew_point_c?.toString() || '',
        windSpeed: editData.wind_speed_kts?.toString() || '',
        windDirection: editData.wind_dir?.toString() || '',
        humidity: editData.rh_percent?.toString() || '',
        cloudBase: editData.clouds || '',
        visibility: editData.visibility != null ? (Number(editData.visibility) / 1000).toString() : '',
        pressure: editData.qnh_hpa?.toString() || '',
        remarks: editData.remarks || ''
      });
    } else if (prefillMetar) {
      setFields((prev) => ({
        ...prev,
        temperature: prefillMetar.dry_temp_c != null ? String(prefillMetar.dry_temp_c) : '',
        dewPoint: prefillMetar.dew_point_c != null ? String(prefillMetar.dew_point_c) : '',
        windSpeed: prefillMetar.wind_speed_kts != null ? String(prefillMetar.wind_speed_kts) : '',
        windDirection:
          prefillMetar.wind_dir != null && prefillMetar.wind_dir !== 'VRB'
            ? String(prefillMetar.wind_dir)
            : '',
        humidity: prefillMetar.rh_percent != null ? String(prefillMetar.rh_percent) : '',
        cloudBase: prefillMetar.clouds || '',
        visibility:
          prefillMetar.visibility != null
            ? (Number(prefillMetar.visibility) >= 9999
                ? '10'
                : (Number(prefillMetar.visibility) / 1000).toFixed(1))
            : '',
        pressure: prefillMetar.qnh_hpa != null ? String(prefillMetar.qnh_hpa) : ''
      }));
    }
  }, [editData, prefillMetar]);

  const update = (key: keyof FieldState, value: string) =>
    setFields((previous) => ({ ...previous, [key]: value }));

  const addThreeHours = () => {
    if (!fields.targetTime) return;
    const d = new Date(fields.targetTime + 'Z');
    d.setUTCHours(d.getUTCHours() + 3);
    update('targetTime', formatToUtcDatetime(d));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSuccessMessage('');
    setErrorMessage('');
    try {
      const parseField = (val: string) => {
        if (!val || val === '--' || val.trim() === '') return null;
        const parsed = parseFloat(val);
        return isNaN(parsed) ? null : parsed;
      };

      const windSpeed = parseField(fields.windSpeed);
      const windDir = parseField(fields.windDirection);

      let headwind: number | null = null;
      let crosswind: number | null = null;
      if (windSpeed !== null && windDir !== null) {
        const angleRad = ((windDir - 40) * Math.PI) / 180;
        headwind = Number((windSpeed * Math.cos(angleRad)).toFixed(1));
        crosswind = Number(Math.abs(windSpeed * Math.sin(angleRad)).toFixed(1));
      }

      const visKm = parseField(fields.visibility);
      const payload = {
        target_time: new Date(fields.targetTime + 'Z').toISOString(),
        created_at: new Date(fields.observedTime + 'Z').toISOString(),
        dry_temp_c: parseField(fields.temperature),
        dew_point_c: parseField(fields.dewPoint),
        wind_speed_kts: windSpeed,
        wind_dir: windDir !== null ? windDir : 0,
        rh_percent: parseField(fields.humidity),
        clouds: fields.cloudBase && fields.cloudBase !== '--' ? fields.cloudBase.trim() : null,
        visibility: visKm !== null ? visKm * 1000 : null,
        qnh_hpa: parseField(fields.pressure),
        headwind_kts: headwind,
        crosswind_kts: crosswind,
        remarks: fields.remarks.trim() || null
      };

      if (editData?.id) {
        await axios.put(`${API_BASE}/forecasts/verify/${editData.id}`, payload);
        setSuccessMessage('Verified forecast updated successfully!');
      } else {
        await axios.post(`${API_BASE}/forecasts/verify`, payload);
        setSuccessMessage('Verified forecast published successfully!');
      }

      if (onSaveSuccess) onSaveSuccess();
      setBlockTimer(5);
      setTimeout(() => setSuccessMessage(''), 5000);
    } catch (error: any) {
      console.error('Failed to save verified forecast', error);
      setErrorMessage('Failed to save data: ' + (error.response?.data?.detail || error.message));
      setTimeout(() => setErrorMessage(''), 8000);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="flex flex-col gap-6" onSubmit={handleSave}>
      <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-4">
        {numericFields.map(({ key, label, suffix, placeholder }) => (
          <div key={key}>
            <label htmlFor={key} className="block text-xs text-slate-400">
              {label}
            </label>
            <div className="mt-2 flex items-center rounded-lg border border-line-strong bg-ink px-3 py-2.5 focus-within:border-accent">
              <input
                id={key}
                value={fields[key]}
                placeholder={placeholder}
                onChange={(event) => update(key, event.target.value)}
                inputMode={key === 'cloudBase' ? 'text' : 'decimal'}
                className="w-full bg-transparent text-sm text-slate-100 outline-none placeholder:text-slate-600"
              />
              {suffix && <span className="pl-2 text-xs text-slate-500">{suffix}</span>}
            </div>
          </div>
        ))}
      </div>

      <div>
        <label htmlFor="remarks" className="block text-xs text-slate-400">
          Operational Remarks (optional — printed on Official Take-Off Briefing PDF)
        </label>
        <input
          id="remarks"
          type="text"
          value={fields.remarks}
          onChange={(event) => update('remarks', event.target.value)}
          placeholder="e.g. TEMPO SHRA / PROB30 TSRA / NOSIG"
          className="mt-2 w-full rounded-lg border border-line-strong bg-ink px-3 py-2.5 text-sm text-slate-100 outline-none placeholder:text-slate-600 focus:border-accent"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <label htmlFor="targetTime" className="block text-xs font-medium text-slate-400">
            Target Valid Time &amp; Date (UTC)
          </label>
          <div className="mt-2 flex items-center gap-3 rounded-lg border border-line-strong bg-ink px-3 py-3 focus-within:border-accent">
            <CalendarIcon
              className="h-4 w-4 shrink-0 text-slate-500 cursor-pointer hover:text-slate-300"
              aria-hidden="true"
              onClick={() => {
                const el = document.getElementById('targetTime') as any;
                if (el) {
                  try { el.showPicker(); } catch { el.focus(); }
                }
              }}
            />
            <input
              id="targetTime"
              type="datetime-local"
              value={fields.targetTime}
              onChange={(event) => update('targetTime', event.target.value)}
              className="w-full bg-transparent text-sm text-slate-300 outline-none"
            />
            <button
              type="button"
              onClick={addThreeHours}
              className="rounded border border-line-strong px-2 py-0.5 text-[11px] font-bold text-slate-300 hover:bg-slate-800 focus:outline-none focus:ring-1 focus:ring-accent"
            >
              +3h
            </button>
          </div>
        </div>
        <div>
          <label htmlFor="observedTime" className="block text-xs font-medium text-slate-400">
            Issued At (UTC)
          </label>
          <div className="mt-2 flex items-center gap-3 rounded-lg border border-line-strong bg-ink px-3 py-3 focus-within:border-accent">
            <ClockIcon
              className="h-4 w-4 shrink-0 text-slate-500 cursor-pointer hover:text-slate-300"
              aria-hidden="true"
              onClick={() => {
                const el = document.getElementById('observedTime') as any;
                if (el) {
                  try { el.showPicker(); } catch { el.focus(); }
                }
              }}
            />
            <input
              id="observedTime"
              type="datetime-local"
              value={fields.observedTime}
              onChange={(event) => update('observedTime', event.target.value)}
              className="w-full bg-transparent text-sm text-slate-300 outline-none"
            />
          </div>
        </div>
      </div>

      <div className="flex flex-col items-end gap-4 mt-2 w-full">
        {errorMessage && (
          <div className="w-full flex items-center justify-between rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3">
            <div className="flex flex-col items-start">
              <p className="text-sm font-semibold text-red-400">{errorMessage}</p>
              <p className="text-[11px] text-red-500/70">Please check your inputs or backend logs.</p>
            </div>
          </div>
        )}
        {successMessage && (
          <div className="w-full flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-3">
            <div className="flex items-center gap-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-400">
                <CheckCircle2Icon className="h-5 w-5" />
              </span>
              <div className="flex flex-col items-start">
                <p className="text-sm font-semibold text-emerald-400">{successMessage}</p>
                <p className="text-[11px] text-emerald-500/70">Published live for Pilot Briefing &amp; Official PDF generation.</p>
              </div>
            </div>
          </div>
        )}
        <div className="flex flex-wrap gap-3">
          <input
            type="file"
            ref={fileInputRef}
            onChange={handleFileUpload}
            className="hidden"
            accept=".csv, .xlsx, .xls"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="inline-flex items-center justify-center min-w-[160px] gap-2 rounded-lg border border-slate-700 bg-panel px-6 py-2.5 text-sm font-bold text-white transition-colors hover:bg-slate-800 disabled:opacity-70 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-400"
          >
            {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadIcon className="h-4 w-4" />}
            {uploading ? 'Uploading...' : 'Upload CSV / Excel'}
          </button>
          <button
            type="submit"
            disabled={saving || blockTimer > 0}
            className="inline-flex items-center justify-center min-w-[200px] gap-2 rounded-lg bg-emerald-600 px-6 py-2.5 text-sm font-bold text-white transition-colors hover:bg-emerald-500 disabled:opacity-70 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400"
          >
            {saving
              ? 'Saving...'
              : blockTimer > 0
                ? `Published (${blockTimer}s)`
                : editData?.id
                  ? 'Update Verified Forecast'
                  : 'Verify & Publish Forecast'}
          </button>
        </div>
      </div>

      {showUploadModal && (
        <UploadPreviewModal
          records={parsedRecords}
          onClose={() => setShowUploadModal(false)}
          onSuccess={() => {
            setShowUploadModal(false);
            setSuccessMessage('CSV/Excel forecasts verified and published successfully!');
            setTimeout(() => setSuccessMessage(''), 5000);
            if (onSaveSuccess) onSaveSuccess();
          }}
        />
      )}
    </form>
  );
}
