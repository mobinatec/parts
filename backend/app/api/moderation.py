import json
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import get_db
from ..models import Part,MarketplaceOffer,MarketplaceProduct,MarketplaceStore,CommerceListing,SupplierInventory,Supplier,AuditLog
from ..core.deps import current_user,require_roles
router=APIRouter(prefix="/admin/moderation",tags=["Admin moderation"])
admin=Depends(require_roles("ADMIN","SUPER_ADMIN"))

@router.get("/queue")
async def queue(user=admin,db:AsyncSession=Depends(get_db)):
 out=[]
 parts=(await db.scalars(select(Part).where(Part.approval_status=="PENDING").order_by(Part.id.desc()))).all()
 for x in parts: out.append({"kind":"CATALOG_PART","id":x.id,"title":x.name,"subtitle":x.oem,"seller":"کاتالوگ استاتور","created_at":None,"payload":{"category":x.category,"brand":x.brand,"price":str(x.price)}})
 offers=(await db.execute(select(MarketplaceOffer,MarketplaceStore,Part).join(MarketplaceStore,MarketplaceStore.id==MarketplaceOffer.store_id).join(Part,Part.id==MarketplaceOffer.part_id).where(MarketplaceOffer.approval_status=="PENDING").order_by(MarketplaceOffer.id.desc()))).all()
 for o,s,p in offers: out.append({"kind":"STORE_OFFER","id":o.id,"title":p.name,"subtitle":p.oem,"seller":s.name,"created_at":o.created_at.isoformat() if o.created_at else None,"payload":{"price":str(o.price),"stock":o.stock,"warranty":o.warranty}})
 inventory=(await db.execute(select(SupplierInventory,Supplier,Part).join(Supplier,Supplier.id==SupplierInventory.supplier_id).join(Part,Part.id==SupplierInventory.part_id).where(SupplierInventory.approval_status=="PENDING").order_by(SupplierInventory.id.desc()))).all()
 for row,s,p in inventory: out.append({"kind":"SUPPLIER_INVENTORY","id":row.id,"title":p.name,"subtitle":p.oem,"seller":s.name,"created_at":row.updated_at.isoformat() if row.updated_at else None,"payload":{"price":str(row.unit_price),"stock":row.stock,"condition":row.condition,"sku":row.sku}})
 products=(await db.execute(select(MarketplaceProduct,MarketplaceStore).join(MarketplaceStore,MarketplaceStore.id==MarketplaceProduct.store_id).where(MarketplaceProduct.status=="PENDING").order_by(MarketplaceProduct.id.desc()))).all()
 for p,s in products: out.append({"kind":"STORE_PRODUCT","id":p.id,"title":p.title,"subtitle":p.oem,"seller":s.name,"created_at":p.created_at.isoformat() if p.created_at else None,"payload":{"price":str(p.price),"stock":p.stock,"category":p.category}})
 listings=(await db.scalars(select(CommerceListing).where(CommerceListing.status=="PENDING").order_by(CommerceListing.id.desc()))).all()
 for x in listings: out.append({"kind":x.listing_type,"id":x.id,"title":x.title,"subtitle":x.description[:180],"seller":str(x.seller_user_id or "—"),"created_at":x.created_at.isoformat() if x.created_at else None,"payload":json.loads(x.payload or "{}")})
 return {"total":len(out),"items":out}

@router.put("/{kind}/{item_id}")
async def review(kind:str,item_id:int,data:dict,user=admin,db:AsyncSession=Depends(get_db)):
 status=str(data.get("status") or "").upper()
 if status not in {"APPROVED","REJECTED"}: raise HTTPException(422,"وضعیت بررسی باید تأیید یا رد باشد")
 note=str(data.get("note") or "")[:2000]
 now=datetime.utcnow()
 if kind=="CATALOG_PART":
  row=await db.get(Part,item_id)
  if not row: raise HTTPException(404,"کالا پیدا نشد")
  row.approval_status=status;row.approval_note=note;row.reviewed_at=now;row.reviewed_by=user.id
 elif kind=="STORE_OFFER":
  row=await db.get(MarketplaceOffer,item_id)
  if not row: raise HTTPException(404,"پیشنهاد فروش پیدا نشد")
  row.approval_status=status;row.approval_note=note;row.reviewed_at=now;row.reviewed_by=user.id;row.is_active=(status=="APPROVED")
 elif kind=="SUPPLIER_INVENTORY":
  row=await db.get(SupplierInventory,item_id)
  if not row: raise HTTPException(404,"موجودی تأمین‌کننده پیدا نشد")
  row.approval_status=status;row.approval_note=note;row.reviewed_at=now;row.reviewed_by=user.id
 elif kind=="STORE_PRODUCT":
  row=await db.get(MarketplaceProduct,item_id)
  if not row: raise HTTPException(404,"محصول فروشگاه پیدا نشد")
  row.status="ACTIVE" if status=="APPROVED" else "REJECTED"
 elif kind in {"AUCTION","TENDER","CLEARANCE"}:
  row=await db.get(CommerceListing,item_id)
  if not row or row.listing_type!=kind: raise HTTPException(404,"آگهی پیدا نشد")
  row.status=status
  row.approval_note=note;row.reviewed_at=now;row.reviewed_by=user.id
 else: raise HTTPException(404,"نوع مورد برای بررسی معتبر نیست")
 db.add(AuditLog(user_id=user.id,action="COMMERCE_MODERATION_"+status,resource=f"{kind}:{item_id}"))
 await db.commit()
 return {"success":True,"kind":kind,"id":item_id,"status":status}

@router.post("/listings")
async def submit_listing(data:dict,user=Depends(current_user),db:AsyncSession=Depends(get_db)):
 kind=str(data.get("listing_type") or "").upper()
 if kind not in {"AUCTION","TENDER","CLEARANCE"}: raise HTTPException(422,"نوع آگهی معتبر نیست")
 title=str(data.get("title") or "").strip()[:220]
 if len(title)<3: raise HTTPException(422,"عنوان آگهی الزامی است")
 payload=data.get("payload") or {}
 if not isinstance(payload,dict): raise HTTPException(422,"جزئیات آگهی معتبر نیست")
 row=CommerceListing(listing_type=kind,seller_user_id=user.id,title=title,description=str(data.get("description") or "")[:5000],payload=json.dumps(payload,ensure_ascii=False),status="PENDING")
 db.add(row);await db.commit();await db.refresh(row)
 return {"success":True,"id":row.id,"status":"PENDING","message":"آگهی برای بررسی مدیر ارسال شد و تا تأیید منتشر نخواهد شد."}

@router.get("/listings")
async def public_listings(listing_type:str="",db:AsyncSession=Depends(get_db)):
 q=select(CommerceListing).where(CommerceListing.status=="APPROVED")
 if listing_type: q=q.where(CommerceListing.listing_type==listing_type.upper())
 rows=(await db.scalars(q.order_by(CommerceListing.id.desc()).limit(500))).all()
 return [{"id":x.id,"listing_type":x.listing_type,"title":x.title,"description":x.description,"payload":json.loads(x.payload or "{}"),"created_at":x.created_at.isoformat() if x.created_at else None} for x in rows]
