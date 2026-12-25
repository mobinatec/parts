import {Capacitor} from '@capacitor/core';
import React, { useEffect, useState } from 'react';
import { Download, Smartphone, ShieldCheck, X } from 'lucide-react';

export default function AndroidInstallBanner() {
  const [release, setRelease] = useState(null);
  const [dismissed, setDismissed] = useState(false);
  useEffect(() => {
    let alive = true;
    fetch((Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1')+'/android-releases/latest').then(r => r.ok ? r.json() : null)
      .then(data => { if (alive && data?.available) setRelease(data); }).catch(() => {});
    return () => { alive = false; };
  }, []);
  if (!release || dismissed) return null;
  const android = /Android/i.test(navigator.userAgent);
  return <section className="android-install-banner" dir="rtl" aria-label="دانلود اپلیکیشن اندروید استاتور">
    <div className="android-install-copy"><span className="android-install-icon"><Smartphone/></span><div><b>استاتور؛ همیشه همراه شما</b><p>{android ? `نسخه ${release.version} آماده نصب روی گوشی شماست.` : `اپلیکیشن اندروید استاتور، نسخه ${release.version} را دریافت کنید.`}</p></div></div>
    <div className="android-install-actions"><a href={release.download_url || ((Capacitor.isNativePlatform()?'https://partstator.ir/api/v1':'/api/v1')+'/android-releases/latest/download')} className="android-install-button" download><Download size={17}/> {android ? 'دانلود و نصب اپ' : 'دریافت اپ اندروید'}</a><span><ShieldCheck size={14}/> دانلود مستقیم از سرور استاتور</span></div>
    <button type="button" className="android-install-dismiss" aria-label="بستن" onClick={()=>setDismissed(true)}><X size={17}/></button>
  </section>;
}
