import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import MarketplaceStore, MarketplaceOffer, MarketplaceLedger, MarketplacePayout, MarketplaceSetting, MarketplaceProduct, Part, User, Category, Order, OrderItem, AuditLog
from ..core.security import hash_password, make_access, make_refresh
from ..core.rate_limit import check_limit
from ..core.deps import current_user, require_roles

router=APIRouter(prefix="/marketplace",tags=["Marketplace"])
admin=Depends(require_roles("ADMIN","SUPER_ADMIN"))
DEFAULT_PLANS=[
 {"code":"COMMISSION","name":"شروع آسان","monthly_fee":0,"commission_rate":10,"description":"بدون اجاره ماهانه؛ پرداخت کارمزد از فروش موفق"},
 {"code":"GROWTH","name":"رشد حرفه‌ای","monthly_fee":490000,"commission_rate":6,"description":"اشتراک ماهانه با کارمزد کمتر و امکانات فروشگاهی بیشتر"},
 {"code":"BUSINESS","name":"کسب‌وکار ویژه","monthly_fee":1490000,"commission_rate":3,"description":"برای فروشگاه‌های پرتراکنش با کارمزد کمتر"},
]

def trial_info(s):
 start=s.created_at or datetime.utcnow()
 remaining=max(0,30-max(0,(datetime.utcnow()-start).days))
 return {"plan_code":"TRIAL" if remaining>0 else "EXPIRED","trial_started_at":start.isoformat(),"trial_ends_at":(start+timedelta(days=30)).isoformat(),"trial_days_remaining":remaining,"trial_active":remaining>0,"product_limit":20}

def store_activity_list(value):
 try:
  parsed=json.loads(value or "[]")
  if isinstance(parsed,list): return list(dict.fromkeys(str(x).strip() for x in parsed if str(x).strip()))
 except (TypeError,ValueError):
  pass
 return [str(value).strip()] if str(value or "").strip() else []

def store_city_list(value):
 try:
  parsed=json.loads(value or "[]")
  if isinstance(parsed,list): return list(dict.fromkeys(str(x).strip() for x in parsed if str(x).strip()))
 except (TypeError,ValueError):
  pass
 return [str(value).strip()] if str(value or "").strip() else []

def store_out(s):
 activities=store_activity_list(s.activity_type)
 cities=store_city_list(s.city)
 return {"id":s.id,"owner_user_id":s.owner_user_id,"name":s.name,"slug":s.slug,"description":s.description,"logo_url":s.logo_url or "","phone":s.phone,"city":cities[0] if cities else "","cities":cities,"address":s.address,"national_id":s.national_id,"registration_no":s.registration_no,"payout_iban":s.payout_iban,"payout_name":s.payout_name,"plan_code":s.plan_code,"status":s.status,"commission_rate":float(s.commission_rate or 0),"created_at":s.created_at.isoformat() if s.created_at else None,"approved_at":s.approved_at.isoformat() if s.approved_at else None,"activity_type":activities[0] if activities else "","activity_types":activities,**trial_info(s)}

def slugify(value):
 value=re.sub(r"[^\w\u0600-\u06FF-]+","-",str(value or "").strip().lower()).strip("-")
 return (value[:150] or "store")

async def settings(db):
 row=await db.scalar(select(MarketplaceSetting).where(MarketplaceSetting.key=="plans"))
 if not row:
  row=MarketplaceSetting(key="plans",value=json.dumps(DEFAULT_PLANS,ensure_ascii=False))
  db.add(row);await db.flush()
 try: plans=json.loads(row.value)
 except Exception: plans=DEFAULT_PLANS
 return plans

@router.get("/plans")
async def get_plans(db:AsyncSession=Depends(get_db)):
 return await settings(db)

@router.post("/register-store")
async def register_store(data:dict,request:Request,db:AsyncSession=Depends(get_db)):
 await check_limit(request,"register-store",5,60)
 phone=str(data.get("phone") or "").strip()
 password=str(data.get("password") or "")
 name=str(data.get("name") or "").strip()[:180]
 cities=data.get("city") or data.get("cities") or []
 if isinstance(cities,str): cities=[cities]
 if not isinstance(cities,list): raise HTTPException(422,"فهرست شهرها نامعتبر است")
 cities=list(dict.fromkeys(str(x).strip()[:100] for x in cities if str(x).strip()))
 city=cities[0] if cities else ""
 activity_types=data.get("activity_types") or ([data.get("activity_type")] if data.get("activity_type") else [])
 if not isinstance(activity_types,list): raise HTTPException(422,"زمینه‌های فعالیت نامعتبر است")
 activity_types=list(dict.fromkeys(str(x).strip()[:100] for x in activity_types if str(x).strip()))
 if not activity_types: raise HTTPException(422,"حداقل یک زمینه فعالیت فروشگاه را انتخاب کنید")
 activity_type=json.dumps(activity_types,ensure_ascii=False)
 if not re.fullmatch(r"09\d{9}",phone): raise HTTPException(422,"شماره موبایل باید به شکل 09xxxxxxxxx وارد شود")
 if len(password)<8: raise HTTPException(422,"رمز عبور باید حداقل ۸ نویسه باشد")
 if len(name)<2: raise HTTPException(422,"نام فروشگاه حداقل ۲ نویسه باشد")
 if not cities or any(len(x)<2 for x in cities): raise HTTPException(422,"حداقل یک شهر معتبر انتخاب کنید")
 if await db.scalar(select(User).where(User.phone==phone)): raise HTTPException(409,"این شماره موبایل قبلاً در استاتور ثبت شده است؛ برای ساخت حساب مغازه‌دار از شماره دیگری استفاده کنید.")
 user=User(phone=phone,full_name=name,password_hash=hash_password(password),role="SHOPKEEPER",city=city,address=str(data.get("address") or "")[:2000])
 db.add(user);await db.flush()
 store=MarketplaceStore(owner_user_id=user.id,name=name,slug=slugify(name)+"-"+str(user.id),description=str(data.get("description") or "")[:3000],logo_url=str(data.get("logo_url") or "")[:2800000],phone=phone,city=json.dumps(cities,ensure_ascii=False),address=str(data.get("address") or "")[:2000],activity_type=activity_type,plan_code="TRIAL",commission_rate=10,status="APPROVED",approved_at=datetime.utcnow())
 db.add(store)
 db.add(AuditLog(user_id=user.id,action="REGISTER_SHOPKEEPER",resource="MARKETPLACE_STORE",ip=request.client.host if request.client else "",user_agent=request.headers.get("user-agent","")))
 await db.commit();await db.refresh(store)
 return {"success":True,"access_token":make_access(str(user.id),user.role),"refresh_token":make_refresh(str(user.id)),"user":{"id":user.id,"phone":user.phone,"full_name":user.full_name,"role":user.role,"is_active":user.is_active},"store":store_out(store),"message":"حساب مغازه‌دار و فروشگاه شما ساخته شد؛ دوره آزمایشی ۳۰ روزه فعال است."}

@router.post("/apply")
async def apply_store(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 name=str(data.get("name") or "").strip()[:180]
 if len(name)<2: raise HTTPException(422,"نام فروشگاه حداقل ۲ نویسه باشد")
 existing=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if existing:
  if existing.status=="APPROVED": return {"success":True,"store":store_out(existing),"message":"فروشگاه شما از قبل فعال است."}
  row=existing
 else:
  row=MarketplaceStore(owner_user_id=user.id,name=name,slug=slugify(name)+"-"+str(user.id))
  db.add(row)
 row.name=name;row.activity_type=json.dumps(data.get("activity_types") or ([data.get("activity_type")] if data.get("activity_type") else store_activity_list(row.activity_type)),ensure_ascii=False);row.description=str(data.get("description") or "")[:3000];row.logo_url=str(data.get("logo_url") or row.logo_url or "")[:2800000];row.phone=str(data.get("phone") or user.phone or "")[:24];city_values=data.get("city") or data.get("cities") or ([user.city] if user.city else [])
 if isinstance(city_values,str): city_values=[city_values]
 city_values=list(dict.fromkeys(str(x).strip()[:100] for x in city_values if str(x).strip()))
 row.city=json.dumps(city_values,ensure_ascii=False) if city_values else ""
 row.address=str(data.get("address") or "")[:2000]
 row.plan_code="TRIAL";row.commission_rate=10;row.status="APPROVED";row.approved_at=datetime.utcnow()
 if user.role=="CUSTOMER": user.role="SHOPKEEPER"
 await db.commit();await db.refresh(row)
 return {"success":True,"store":store_out(row),"message":"فروشگاه شما ساخته شد؛ دوره آزمایشی ۳۰ روزه فعال است."}

IRAN_DIRECTORY_CITIES = [
 "آبادان","آباده","آمل","اردبیل","اراک","ارومیه","اصفهان","اشتهارد","اندیمشک","اهواز","ایلام",
 "بابل","بابلسر","بندرعباس","بندر انزلی","بروجرد","بم","بهبهان","بوکان","بوشهر",
 "تاکستان","تبریز","تربت حیدریه","تهران","جاجرود","جیرفت","چابهار","خرم‌آباد","خرمشهر","خمینی‌شهر",
 "دامغان","دزفول","رامسر","رفسنجان","رشت","زابل","زاهدان","زرند","زنجان","ساری","ساوه",
 "سبزوار","سمنان","سنندج","سیرجان","شاهرود","شهرکرد","شیراز","فلاورجان","فومن","قائم‌شهر",
 "قزوین","قم","کاشان","کازرون","کرج","کرمان","کرمانشاه","کیش","گرگان","لار","لاهیجان",
 "ماهشهر","مراغه","مرند","مشهد","ملایر","نیشابور","همدان","یاسوج","یزد"
]

@router.get("/directory-filters")
async def marketplace_directory_filters(db:AsyncSession=Depends(get_db)):
    # Directory filters are global: include cities and categories even when no approved store currently uses them.
    city_rows=(await db.execute(select(MarketplaceStore.city).where(func.trim(MarketplaceStore.city)!="").union(
        select(User.city).where(func.trim(User.city)!="")
    ))).all()
    stored_cities={city for row in city_rows if row[0] for city in store_city_list(row[0])}
    cities=sorted(set(IRAN_DIRECTORY_CITIES)|stored_cities,key=lambda x:x)
    category_rows=(await db.scalars(select(Category.name).where(Category.is_active.is_(True)))).all()
    part_categories=(await db.execute(select(Part.category).where(func.trim(Part.category)!="").distinct())).all()
    product_categories=(await db.execute(select(MarketplaceProduct.category).where(func.trim(MarketplaceProduct.category)!="").distinct())).all()
    store_activity_rows=(await db.scalars(select(MarketplaceStore.activity_type).where(func.coalesce(func.trim(MarketplaceStore.activity_type),"")!="").distinct())).all()
    store_activities={activity for value in store_activity_rows for activity in store_activity_list(value)}
    categories=sorted({str(x).strip() for x in category_rows if x}|{str(row[0]).strip() for row in part_categories if row[0]}|{str(row[0]).strip() for row in product_categories if row[0]}|store_activities,key=lambda x:x)
    return {"cities":cities,"categories":categories}

@router.get("/stores")
async def public_stores(db:AsyncSession=Depends(get_db)):
 rows=(await db.scalars(select(MarketplaceStore).where(MarketplaceStore.status=="APPROVED").order_by(MarketplaceStore.name))).all()
 product_counts=dict((await db.execute(select(MarketplaceProduct.store_id,func.count(MarketplaceProduct.id)).where(MarketplaceProduct.status=="ACTIVE").group_by(MarketplaceProduct.store_id))).all())
 offer_counts=dict((await db.execute(select(MarketplaceOffer.store_id,func.count(MarketplaceOffer.id)).where(MarketplaceOffer.is_active.is_(True),MarketplaceOffer.approval_status=='APPROVED',MarketplaceOffer.stock>0).group_by(MarketplaceOffer.store_id))).all())
 categories_by_store={}
 for store in rows:
  for activity in store_activity_list(store.activity_type): categories_by_store.setdefault(store.id,set()).add(activity)
 for store_id,category in (await db.execute(select(MarketplaceProduct.store_id,MarketplaceProduct.category).where(MarketplaceProduct.status.in_(("ACTIVE","PENDING")),func.coalesce(func.trim(MarketplaceProduct.category),"")!="").distinct())).all():
  clean=str(category or "").strip()
  if clean: categories_by_store.setdefault(store_id,set()).add(clean)
 # Include categories from active catalog offers for stores using the legacy offer model.
 for store_id,category in (await db.execute(select(MarketplaceOffer.store_id,Part.category).join(Part,Part.id==MarketplaceOffer.part_id).where(MarketplaceOffer.is_active.is_(True),func.coalesce(func.trim(Part.category),"")!="").distinct())).all():
  clean=str(category or "").strip()
  if clean: categories_by_store.setdefault(store_id,set()).add(clean)
 owner_ids=[s.owner_user_id for s in rows]
 owner_cities={u.id:u.city for u in (await db.scalars(select(User).where(User.id.in_(owner_ids)))).all()} if owner_ids else {}
 return [{"id":x.id,"name":x.name,"slug":x.slug,"city":(store_city_list(x.city)[0] if store_city_list(x.city) else owner_cities.get(x.owner_user_id) or ""),"cities":(store_city_list(x.city) or ([owner_cities.get(x.owner_user_id)] if owner_cities.get(x.owner_user_id) else [])),"description":x.description,"logo_url":x.logo_url or "","phone":x.phone,"created_at":x.created_at.isoformat() if x.created_at else None,"product_count":int(product_counts.get(x.id,0)),"offer_count":int(offer_counts.get(x.id,0)),"categories":sorted(categories_by_store.get(x.id,set()))} for x in rows]

@router.put("/seller/store-profile")
async def update_seller_store_profile(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: raise HTTPException(404,"فروشگاه شما ثبت نشده است")
 if "name" in data:
  name=str(data.get("name") or "").strip()[:180]
  if len(name)<2: raise HTTPException(422,"نام فروشگاه حداقل ۲ نویسه باشد")
  store.name=name
 if "description" in data: store.description=str(data.get("description") or "")[:3000]
 if "phone" in data: store.phone=str(data.get("phone") or "")[:24]
 if "city" in data:
  cities=data.get("city") or data.get("cities") or []
  if isinstance(cities,str): cities=[cities]
  if not isinstance(cities,list): raise HTTPException(422,"فهرست شهرها نامعتبر است")
  clean_cities=list(dict.fromkeys(str(x).strip()[:100] for x in cities if str(x).strip()))
  if not clean_cities: raise HTTPException(422,"حداقل یک شهر انتخاب کنید")
  store.city=json.dumps(clean_cities,ensure_ascii=False)
 if "address" in data: store.address=str(data.get("address") or "")[:2000]
 if "logo_url" in data:
  logo=str(data.get("logo_url") or "")
  if logo and not (logo.startswith("data:image/png;base64,") or logo.startswith("data:image/jpeg;base64,") or logo.startswith("data:image/webp;base64,") or logo.startswith("https://")):
   raise HTTPException(422,"فرمت تصویر فروشگاه معتبر نیست")
  if len(logo)>2900000: raise HTTPException(413,"حجم تصویر فروشگاه باید کمتر از ۲ مگابایت باشد")
  store.logo_url=logo
 await db.commit();await db.refresh(store)
 return {"success":True,"store":store_out(store)}

@router.get("/offers")
async def public_offers(db:AsyncSession=Depends(get_db)):
 rows=(await db.execute(select(MarketplaceOffer,MarketplaceStore,Part).join(MarketplaceStore,MarketplaceStore.id==MarketplaceOffer.store_id).join(Part,Part.id==MarketplaceOffer.part_id).where(MarketplaceStore.status=="APPROVED",MarketplaceOffer.is_active.is_(True),MarketplaceOffer.stock>0,Part.active.is_(True)).order_by(MarketplaceOffer.id.desc()).limit(500))).all()
 return [{"offer_id":o.id,"store_id":s.id,"store_name":s.name,"store_slug":s.slug,"city":(store_city_list(s.city)[0] if store_city_list(s.city) else ""),"cities":store_city_list(s.city),"part_id":p.id,"name":p.name,"oem":p.oem,"brand":p.brand,"image_url":p.image_url,"price":float(o.price or 0),"stock":o.stock,"warranty":o.warranty,"delivery_days":o.delivery_days} for o,s,p in rows]

@router.get("/stores/{slug}/offers")
async def public_store_offers(slug:str,db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.slug==slug,MarketplaceStore.status=="APPROVED"))
 if not store: raise HTTPException(404,"فروشگاه پیدا نشد")
 rows=(await db.execute(select(MarketplaceOffer,Part).join(Part,Part.id==MarketplaceOffer.part_id).where(MarketplaceOffer.store_id==store.id,MarketplaceOffer.is_active.is_(True),MarketplaceOffer.approval_status=='APPROVED',Part.active.is_(True)).order_by(MarketplaceOffer.id.desc()))).all()
 return {"store":{"name":store.name,"slug":store.slug,"city":(store_city_list(store.city)[0] if store_city_list(store.city) else ""),"cities":store_city_list(store.city),"description":store.description},"offers":[{"id":o.id,"part_id":p.id,"name":p.name,"oem":p.oem,"brand":p.brand,"image_url":p.image_url,"price":float(o.price or 0),"stock":o.stock,"warranty":o.warranty,"delivery_days":o.delivery_days} for o,p in rows]}

@router.get("/seller/me")
async def seller_me(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: return {"store":None}
 offers=await db.scalar(select(func.count(MarketplaceOffer.id)).where(MarketplaceOffer.store_id==store.id)) or 0
 held=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.store_id==store.id,MarketplaceLedger.status=="ON_HOLD")) or 0
 review=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.store_id==store.id,MarketplaceLedger.status=="REVIEW")) or 0
 available=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.store_id==store.id,MarketplaceLedger.status=="AVAILABLE")) or 0
 payouts=await db.scalar(select(func.coalesce(func.sum(MarketplacePayout.amount),0)).where(MarketplacePayout.store_id==store.id,MarketplacePayout.status.in_(["REQUESTED","APPROVED"]))) or 0
 return {"store":store_out(store),"subscription":trial_info(store),"offers":offers,"held_balance":float(held),"review_balance":float(review),"available_balance":float(available),"payouts_in_process":float(payouts),"withdrawable":max(0,float(available)-float(payouts))}

@router.get("/seller/offers")
async def seller_offers(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: raise HTTPException(404,"فروشگاه شما ثبت نشده است")
 rows=(await db.execute(select(MarketplaceOffer,Part).join(Part,Part.id==MarketplaceOffer.part_id).where(MarketplaceOffer.store_id==store.id).order_by(MarketplaceOffer.id.desc()))).all()
 return [{"id":o.id,"part_id":p.id,"name":p.name,"oem":p.oem,"price":float(o.price or 0),"stock":o.stock,"warranty":o.warranty,"delivery_days":o.delivery_days,"is_active":o.is_active} for o,p in rows]

@router.get("/seller/orders")
async def seller_orders(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: raise HTTPException(404,"فروشگاه شما ثبت نشده است")
 rows=(await db.execute(select(OrderItem,Order).join(Order,Order.id==OrderItem.order_id).where(OrderItem.seller_store_id==store.id).order_by(Order.id.desc()).limit(300))).all()
 return [{"order_id":o.id,"created_at":o.created_at.isoformat() if o.created_at else None,"order_status":o.status,"payment_status":o.payment_status,"product_name":i.product_name,"product_oem":i.product_oem,"quantity":i.quantity,"unit_price":float(i.unit_price or 0),"gross":float((i.unit_price or 0)*i.quantity),"commission":float(i.platform_commission or 0),"seller_net":float(i.seller_net or 0),"shipping_city":o.shipping_city,"tracking_code":o.tracking_code} for i,o in rows]

@router.post("/seller/offers")
async def upsert_offer(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store or store.status!="APPROVED": raise HTTPException(403,"پس از تأیید فروشگاه امکان ثبت پیشنهاد وجود دارد")
 try: part_id=int(data.get("part_id"));price=Decimal(str(data.get("price")));stock=int(data.get("stock") or 0)
 except Exception: raise HTTPException(422,"شناسه قطعه، قیمت و موجودی معتبر نیست")
 part=await db.get(Part,part_id)
 if not part or not part.active: raise HTTPException(404,"قطعه فعال در کاتالوگ استاتور پیدا نشد")
 if price<=0 or stock<0 or stock>100000: raise HTTPException(422,"قیمت باید مثبت و موجودی معتبر باشد")
 row=await db.scalar(select(MarketplaceOffer).where(MarketplaceOffer.store_id==store.id,MarketplaceOffer.part_id==part_id))
 if row is None: row=MarketplaceOffer(store_id=store.id,part_id=part_id);db.add(row)
 row.price=price;row.stock=stock;row.warranty=str(data.get("warranty") or "")[:100];row.delivery_days=max(0,min(90,int(data.get("delivery_days") or 3)));row.is_active=bool(data.get("is_active",True))
 await db.commit();return {"success":True,"id":row.id,"status":"PENDING","message":"پیشنهاد برای بررسی مدیر ارسال شد و تا تأیید منتشر نمی‌شود."}

@router.post("/seller/payouts")
async def request_payout(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id,MarketplaceStore.status=="APPROVED"))
 if not store: raise HTTPException(403,"فروشگاه فعال نیست")
 available=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.store_id==store.id,MarketplaceLedger.status=="AVAILABLE")) or 0
 pending=await db.scalar(select(func.coalesce(func.sum(MarketplacePayout.amount),0)).where(MarketplacePayout.store_id==store.id,MarketplacePayout.status.in_(["REQUESTED","APPROVED"]))) or 0
 try: amount=Decimal(str(data.get("amount")))
 except Exception: raise HTTPException(422,"مبلغ درخواست معتبر نیست")
 if amount<=0 or amount>Decimal(str(available))-Decimal(str(pending)): raise HTTPException(409,"مبلغ بیشتر از مانده قابل برداشت است")
 row=MarketplacePayout(store_id=store.id,amount=amount,status="REQUESTED",note=str(data.get("note") or "")[:1000]);db.add(row);await db.commit()
 return {"success":True,"payout_id":row.id,"status":row.status}


def product_out(p,store=None):
 return {"id":p.id,"store_id":p.store_id,"title":p.title,"slug":p.slug,"description":p.description,"category":p.category,"brand":p.brand,"oem":p.oem,"sku":p.sku,"price":float(p.price or 0),"compare_at_price":float(p.compare_at_price) if p.compare_at_price is not None else None,"stock":p.stock,"image_url":p.image_url,"warranty":p.warranty,"status":p.status,"store_name":store.name if store else None,"store_slug":store.slug if store else None,"city":(store_city_list(store.city)[0] if store_city_list(store.city) else "") if store else None}

@router.get("/products")
async def public_products(q:str="",category:str="",db:AsyncSession=Depends(get_db)):
 stmt=select(MarketplaceProduct,MarketplaceStore).join(MarketplaceStore,MarketplaceStore.id==MarketplaceProduct.store_id).where(MarketplaceStore.status=="APPROVED",MarketplaceProduct.status=="ACTIVE",MarketplaceProduct.stock>0)
 if q.strip():
  term="%"+q.strip()[:100]+"%"
  stmt=stmt.where((MarketplaceProduct.title.ilike(term))|(MarketplaceProduct.oem.ilike(term))|(MarketplaceProduct.brand.ilike(term))|(MarketplaceStore.name.ilike(term)))
 if category.strip(): stmt=stmt.where(MarketplaceProduct.category==category.strip()[:100])
 rows=(await db.execute(stmt.order_by(MarketplaceProduct.id.desc()).limit(500))).all()
 return [product_out(p,s) for p,s in rows]

@router.get("/stores/{slug}")
async def public_storefront(slug:str,db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.slug==slug,MarketplaceStore.status=="APPROVED"))
 if not store: raise HTTPException(404,"فروشگاه پیدا نشد")
 products=(await db.scalars(select(MarketplaceProduct).where(MarketplaceProduct.store_id==store.id,MarketplaceProduct.status=="ACTIVE",MarketplaceProduct.stock>0).order_by(MarketplaceProduct.id.desc()))).all()
 return {"store":store_out(store),"products":[product_out(p,store) for p in products]}

@router.get("/seller/products")
async def seller_products(user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: raise HTTPException(404,"فروشگاه شما ثبت نشده است")
 rows=(await db.scalars(select(MarketplaceProduct).where(MarketplaceProduct.store_id==store.id).order_by(MarketplaceProduct.id.desc()))).all()
 return [product_out(p,store) for p in rows]

@router.post("/seller/products")
async def create_seller_product(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id,MarketplaceStore.status=="APPROVED"))
 if not store: raise HTTPException(403,"پس از تأیید فروشگاه امکان ثبت محصول وجود دارد")
 trial=trial_info(store)
 if not trial["trial_active"]: raise HTTPException(403,"دوره رایگان فروشگاه تمام شده است؛ برای ثبت محصول اشتراک خود را ارتقا دهید.")
 product_count=await db.scalar(select(func.count(MarketplaceProduct.id)).where(MarketplaceProduct.store_id==store.id)) or 0
 if product_count>=trial["product_limit"]: raise HTTPException(403,"در دوره رایگان حداکثر ۲۰ قطعه می‌توانید ثبت کنید؛ برای افزایش سقف، اشتراک را ارتقا دهید.")
 title=str(data.get("title") or "").strip()[:180]
 if len(title)<2: raise HTTPException(422,"نام محصول حداقل ۲ نویسه باشد")
 try: price=Decimal(str(data.get("price")));stock=int(data.get("stock") or 0)
 except Exception: raise HTTPException(422,"قیمت و موجودی معتبر نیست")
 if price<=0 or stock<0 or stock>100000: raise HTTPException(422,"قیمت باید مثبت و موجودی معتبر باشد")
 compare=None
 if data.get("compare_at_price") not in (None,""):
  try: compare=Decimal(str(data.get("compare_at_price")))
  except Exception: raise HTTPException(422,"قیمت قبلی معتبر نیست")
  if compare<price: raise HTTPException(422,"قیمت قبلی نباید کمتر از قیمت فروش باشد")
 row=MarketplaceProduct(store_id=store.id,title=title,slug=slugify(title)+"-"+str(user.id)+"-"+str(datetime.utcnow().timestamp()).replace(".",""),description=str(data.get("description") or "")[:5000],category=str(data.get("category") or "")[:100],brand=str(data.get("brand") or "")[:100],oem=str(data.get("oem") or "")[:80],sku=str(data.get("sku") or "")[:80],price=price,compare_at_price=compare,stock=stock,image_url=str(data.get("image_url") or "")[:700],warranty=str(data.get("warranty") or "")[:100],status="PENDING")
 db.add(row);await db.commit();await db.refresh(row)
 return {"success":True,"product":product_out(row,store),"message":"محصول ثبت شد و پس از بررسی مدیر در ویترین فروشگاه نمایش داده می‌شود."}

@router.put("/seller/products/{product_id}")
async def update_seller_product(product_id:int,data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id,MarketplaceStore.status=="APPROVED"))
 if not store: raise HTTPException(403,"فروشگاه فعال نیست")
 row=await db.scalar(select(MarketplaceProduct).where(MarketplaceProduct.id==product_id,MarketplaceProduct.store_id==store.id))
 if not row: raise HTTPException(404,"محصول پیدا نشد")
 title=str(data.get("title",row.title) or "").strip()[:180]
 try: price=Decimal(str(data.get("price",row.price)));stock=int(data.get("stock",row.stock))
 except Exception: raise HTTPException(422,"قیمت و موجودی معتبر نیست")
 if len(title)<2 or price<=0 or stock<0 or stock>100000: raise HTTPException(422,"اطلاعات محصول معتبر نیست")
 compare=None
 if data.get("compare_at_price") not in (None,""):
  try: compare=Decimal(str(data.get("compare_at_price")))
  except Exception: raise HTTPException(422,"قیمت قبلی معتبر نیست")
  if compare<price: raise HTTPException(422,"قیمت قبلی نباید کمتر از قیمت فروش باشد")
 row.title=title;row.description=str(data.get("description",row.description) or "")[:5000];row.category=str(data.get("category",row.category) or "")[:100];row.brand=str(data.get("brand",row.brand) or "")[:100];row.oem=str(data.get("oem",row.oem) or "")[:80];row.sku=str(data.get("sku",row.sku) or "")[:80];row.price=price;row.compare_at_price=compare;row.stock=stock;row.image_url=str(data.get("image_url",row.image_url) or "")[:700];row.warranty=str(data.get("warranty",row.warranty) or "")[:100]
 if row.status in {"ACTIVE","ARCHIVED","REJECTED"}: row.status="PENDING"
 await db.commit();return {"success":True,"product":product_out(row,store),"message":"تغییرات ذخیره شد؛ محصول برای بازبینی دوباره به صف بررسی رفت."}

@router.delete("/seller/products/{product_id}")
async def archive_seller_product(product_id:int,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 store=await db.scalar(select(MarketplaceStore).where(MarketplaceStore.owner_user_id==user.id))
 if not store: raise HTTPException(404,"فروشگاه پیدا نشد")
 row=await db.scalar(select(MarketplaceProduct).where(MarketplaceProduct.id==product_id,MarketplaceProduct.store_id==store.id))
 if not row: raise HTTPException(404,"محصول پیدا نشد")
 row.status="ARCHIVED";await db.commit();return {"success":True}

@router.get("/admin/products")
async def admin_products(user=admin,db:AsyncSession=Depends(get_db)):
 rows=(await db.execute(select(MarketplaceProduct,MarketplaceStore).join(MarketplaceStore,MarketplaceStore.id==MarketplaceProduct.store_id).order_by(MarketplaceProduct.id.desc()).limit(1000))).all()
 return [product_out(p,s) for p,s in rows]

@router.put("/admin/products/{product_id}")
async def admin_review_product(product_id:int,data:dict,user=admin,db:AsyncSession=Depends(get_db)):
 row=await db.get(MarketplaceProduct,product_id)
 if not row: raise HTTPException(404,"محصول پیدا نشد")
 status=str(data.get("status") or "").upper()
 if status not in {"ACTIVE","REJECTED","ARCHIVED"}: raise HTTPException(422,"وضعیت محصول معتبر نیست")
 if status=="ACTIVE":
  store=await db.get(MarketplaceStore,row.store_id)
  if not store or store.status!="APPROVED": raise HTTPException(409,"ابتدا فروشگاه باید تأیید شده باشد")
 row.status=status;await db.commit();return {"success":True,"status":row.status}

@router.get("/admin/overview")
async def admin_overview(user=admin,db:AsyncSession=Depends(get_db)):
 stores=await db.scalar(select(func.count(MarketplaceStore.id))) or 0
 pending=await db.scalar(select(func.count(MarketplaceStore.id)).where(MarketplaceStore.status=="PENDING")) or 0
 active=await db.scalar(select(func.count(MarketplaceStore.id)).where(MarketplaceStore.status=="APPROVED")) or 0
 offers=await db.scalar(select(func.count(MarketplaceOffer.id))) or 0
 held=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.status=="ON_HOLD")) or 0
 review=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.status=="REVIEW")) or 0
 available=await db.scalar(select(func.coalesce(func.sum(MarketplaceLedger.net_amount),0)).where(MarketplaceLedger.status=="AVAILABLE")) or 0
 payout=await db.scalar(select(func.coalesce(func.sum(MarketplacePayout.amount),0)).where(MarketplacePayout.status=="REQUESTED")) or 0
 return {"stores":stores,"pending_stores":pending,"active_stores":active,"offers":offers,"held_balance":float(held),"review_balance":float(review),"available_balance":float(available),"pending_payouts":float(payout)}

@router.get("/admin/stores")
async def admin_stores(user=admin,db:AsyncSession=Depends(get_db)):
 rows=(await db.scalars(select(MarketplaceStore).order_by(MarketplaceStore.id.desc()))).all()
 return [store_out(x) for x in rows]

@router.put("/admin/stores/{store_id}")
async def admin_update_store(store_id:int,data:dict,user=admin,db:AsyncSession=Depends(get_db)):
 row=await db.get(MarketplaceStore,store_id)
 if not row: raise HTTPException(404,"فروشگاه پیدا نشد")
 status=str(data.get("status") or row.status).upper()
 if status not in {"PENDING","APPROVED","REJECTED","SUSPENDED"}: raise HTTPException(422,"وضعیت فروشگاه معتبر نیست")
 row.status=status
 if status=="APPROVED" and not row.approved_at: row.approved_at=datetime.utcnow()
 if status=="APPROVED":
  owner=await db.get(User,row.owner_user_id)
  if owner and owner.role=="CUSTOMER": owner.role="SUPPLIER"
 if "commission_rate" in data:
  rate=Decimal(str(data["commission_rate"]))
  if rate<0 or rate>100: raise HTTPException(422,"نرخ کارمزد باید بین صفر تا صد باشد")
  row.commission_rate=rate
 await db.commit();return {"success":True,"store":store_out(row)}

@router.get("/admin/ledger")
async def admin_ledger(user=admin,db:AsyncSession=Depends(get_db)):
 rows=(await db.execute(select(MarketplaceLedger,MarketplaceStore).join(MarketplaceStore,MarketplaceStore.id==MarketplaceLedger.store_id).order_by(MarketplaceLedger.id.desc()).limit(500))).all()
 return [{"id":x.id,"store_id":s.id,"store_name":s.name,"order_id":x.order_id,"gross":float(x.gross_amount or 0),"commission":float(x.commission_amount or 0),"net":float(x.net_amount or 0),"status":x.status,"created_at":x.created_at.isoformat() if x.created_at else None} for x,s in rows]

@router.get("/admin/payouts")
async def admin_payouts(user=admin,db:AsyncSession=Depends(get_db)):
 rows=(await db.execute(select(MarketplacePayout,MarketplaceStore).join(MarketplaceStore,MarketplaceStore.id==MarketplacePayout.store_id).order_by(MarketplacePayout.id.desc()))).all()
 return [{"id":x.id,"store_id":s.id,"store_name":s.name,"amount":float(x.amount or 0),"status":x.status,"reference":x.reference,"note":x.note,"iban":s.payout_iban,"payout_name":s.payout_name,"requested_at":x.requested_at.isoformat() if x.requested_at else None} for x,s in rows]

@router.put("/admin/payouts/{payout_id}")
async def process_payout(payout_id:int,data:dict,user=admin,db:AsyncSession=Depends(get_db)):
 row=await db.get(MarketplacePayout,payout_id)
 if not row: raise HTTPException(404,"درخواست تسویه پیدا نشد")
 status=str(data.get("status") or "").upper()
 if status not in {"PAID","REJECTED"}: raise HTTPException(422,"وضعیت تسویه معتبر نیست")
 if row.status!="REQUESTED": raise HTTPException(409,"این درخواست قبلاً پردازش شده است")
 if status=="PAID":
  reference=str(data.get("reference") or "").strip()[:120]
  if not reference: raise HTTPException(422,"ثبت شماره پیگیری انتقال وجه الزامی است")
  row.reference=reference
 row.status=status;row.note=(row.note+"\n"+str(data.get("note") or ""))[:2000];row.processed_at=datetime.utcnow()
 if status=="PAID":
  ledgers=(await db.scalars(select(MarketplaceLedger).where(MarketplaceLedger.store_id==row.store_id,MarketplaceLedger.status=="AVAILABLE").order_by(MarketplaceLedger.id).with_for_update())).all()
  remaining=Decimal(str(row.amount))
  for entry in ledgers:
   if remaining<=0: break
   net=Decimal(str(entry.net_amount or 0))
   if net<=remaining:
    entry.status="PAID_OUT";remaining-=net
   else:
    entry.net_amount=net-remaining;remaining=Decimal("0")
 await db.commit();return {"success":True,"status":row.status}

@router.put("/admin/plans")
async def save_plans(data:dict,user=admin,db:AsyncSession=Depends(get_db)):
 plans=data.get("plans")
 if not isinstance(plans,list) or not plans or len(plans)>10: raise HTTPException(422,"حداقل یک و حداکثر ۱۰ طرح تعریف کنید")
 clean=[];seen=set()
 for p in plans:
  code=str(p.get("code") or "").upper()[:32]
  name=str(p.get("name") or "").strip()[:100]
  if not code or not name or code in seen: raise HTTPException(422,"کد و نام هر طرح باید یکتا و معتبر باشد")
  seen.add(code)
  fee=Decimal(str(p.get("monthly_fee") or 0));rate=Decimal(str(p.get("commission_rate") or 0))
  if fee<0 or rate<0 or rate>100: raise HTTPException(422,"مبلغ اشتراک یا نرخ کارمزد معتبر نیست")
  clean.append({"code":code,"name":name,"monthly_fee":float(fee),"commission_rate":float(rate),"description":str(p.get("description") or "")[:500]})
 row=await db.scalar(select(MarketplaceSetting).where(MarketplaceSetting.key=="plans"))
 if not row: row=MarketplaceSetting(key="plans",value="");db.add(row)
 row.value=json.dumps(clean,ensure_ascii=False)
 await db.commit();return clean

@router.put("/admin/ledger/{entry_id}/release")
async def release_ledger_entry(entry_id:int,user=admin,db:AsyncSession=Depends(get_db)):
 entry=await db.get(MarketplaceLedger,entry_id)
 if not entry: raise HTTPException(404,"رکورد دفترکل پیدا نشد")
 if entry.status!="REVIEW": raise HTTPException(409,"این رکورد در وضعیت بررسی پس از تحویل نیست")
 order=await db.get(Order,entry.order_id) if entry.order_id else None
 if not order or order.payment_status!="PAID" or order.status not in {"DELIVERED","COMPLETED"}:
  raise HTTPException(409,"آزادسازی فقط برای سفارش پرداخت‌شده و تحویل‌شده مجاز است")
 entry.status="AVAILABLE";entry.note=(entry.note+"\nآزادسازی توسط مدیر پس از بررسی دوره اعتراض.")[:2000]
 await db.commit();return {"success":True,"status":entry.status}
