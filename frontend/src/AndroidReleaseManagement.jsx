import {Capacitor} from '@capacitor/core';
import React, { useEffect, useState } from 'react';
import { Download, Upload, Trash2, CheckCircle2, Smartphone, RefreshCw, ShieldCheck } from 'lucide-react';

const API=Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1';
async function request(path, options = {}) {
  const token = localStorage.getItem('access_token');
  const headers = { ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (!(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(API + path, { ...options, headers });
  if (!response.ok) {
    let message = 'عملیات انجام نشد';
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  return response.status === 204 ? null : response.json();
}
const formatSize = bytes => bytes ? (bytes / 1024 / 1024).toFixed(1) + ' مگابایت' : '—';

export default function AndroidReleaseManagement() {
  const [rows, setRows] = useState([]);
  const [version, setVersion] = useState('');
  const [versionCode, setVersionCode] = useState('');
  const [notes, setNotes] = useState('');
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const load = async () => {
    try { setRows(await request('/admin/android-releases')); }
    catch (e) { setError(e.message); }
  };
  useEffect(() => { load(); }, []);

  const upload = async event => {
    event.preventDefault();
    if (!file) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      const body = new FormData();
      body.append('file', file);
      const query = new URLSearchParams({ version, version_code: versionCode, release_notes: notes });
      await request('/admin/android-releases?' + query.toString(), { method: 'POST', body });
      setVersion(''); setVersionCode(''); setNotes(''); setFile(null);
      event.target.reset();
      setSuccess('نسخه بارگذاری شد. برای نمایش عمومی، آن را فعال کنید.');
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const activate = async row => {
    if (!window.confirm(`نسخه ${row.version} برای دانلود عمومی فعال شود؟ نسخه فعال فعلی جایگزین می‌شود.`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await request(`/admin/android-releases/${row.id}/activate`, { method: 'POST' });
      setSuccess('نسخه جدید فعال شد و لینک دانلود سایت به‌روزرسانی شد.');
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const remove = async row => {
    if (!window.confirm(`حذف کامل فایل APK نسخه ${row.version} از سرور؟ این کار قابل بازگشت نیست.`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await request(`/admin/android-releases/${row.id}`, { method: 'DELETE' });
      setSuccess('فایل نسخه از سرور حذف شد.');
      await load();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  return <div className="android-release-admin" dir="rtl">
    <section className="table-card android-release-upload">
      <div className="dash-card-head"><div><h3>انتشار نسخه جدید اندروید</h3><p className="panel-note">فایل APK را بارگذاری کنید؛ سپس از فهرست نسخه‌ها آن را برای کاربران فعال کنید.</p></div><Smartphone/></div>
      <form onSubmit={upload}>
        <div className="android-release-fields">
          <label>شماره نسخه<input required pattern="[0-9]+\.[0-9]+\.[0-9]+([+-][A-Za-z0-9.-]+)?" placeholder="مثلاً 1.0.1" value={version} onChange={e=>setVersion(e.target.value)}/></label>
          <label>کد نسخه (Version Code)<input required type="number" min="1" value={versionCode} onChange={e=>setVersionCode(e.target.value)} placeholder="مثلاً 2"/></label>
          <label className="wide">توضیحات انتشار<textarea rows="2" maxLength="4000" value={notes} onChange={e=>setNotes(e.target.value)} placeholder="تغییرات و اصلاحات این نسخه..."/></label>
          <label className="wide">فایل APK<input required type="file" accept=".apk,application/vnd.android.package-archive" onChange={e=>setFile(e.target.files?.[0] || null)}/><small>حداکثر حجم ۱۵۰ مگابایت؛ فقط فایل APK</small></label>
        </div>
        <button className="primary" type="submit" disabled={busy || !file}><Upload size={16}/> {busy ? 'در حال پردازش...' : 'بارگذاری نسخه'}</button>
      </form>
    </section>
    {error && <div className="error-box" role="alert">{error}</div>}
    {success && <div className="panel-note" role="status">{success}</div>}
    <section className="table-card">
      <div className="dash-card-head"><div><h3>نسخه‌های ثبت‌شده</h3><p className="panel-note">نسخه فعال در سایت و صفحه دانلود عمومی نمایش داده می‌شود.</p></div><button type="button" className="toolbar-btn" onClick={load} disabled={busy}><RefreshCw size={15}/> بروزرسانی</button></div>
      {rows.length ? <div className="android-release-list">{rows.map(row=><article key={row.id} className="android-release-row">
        <div className="android-release-main"><span className="android-release-icon"><Smartphone/></span><div><b>استاتور اندروید · نسخه {row.version}</b><small>کد نسخه: {row.version_code} · {formatSize(row.size)} · {row.created_at ? new Date(row.created_at).toLocaleDateString('fa-IR') : '—'}</small>{row.release_notes && <p>{row.release_notes}</p>}</div></div>
        <div className="android-release-actions">
          {row.active ? <span className="live-pill"><i/> فعال برای دانلود</span> : <button type="button" className="secondary" disabled={busy} onClick={()=>activate(row)}><CheckCircle2 size={15}/> فعال‌سازی</button>}
          <a className="toolbar-btn" href={API + `/android-releases/${row.id}/download`}><Download size={15}/> دانلود</a>
          <button type="button" className="danger" disabled={busy || row.active} title={row.active ? 'ابتدا نسخه دیگری را فعال کنید' : 'حذف کامل فایل'} onClick={()=>remove(row)}><Trash2 size={15}/> حذف فایل</button>
        </div>
      </article>)}</div> : <div className="empty-mini">هنوز نسخه‌ای بارگذاری نشده است.</div>}
      <p className="panel-note"><ShieldCheck size={14}/> حذف نسخه فعال برای جلوگیری از قطع لینک دانلود، در سمت سرور نیز مسدود است.</p>
    </section>
  </div>;
}
