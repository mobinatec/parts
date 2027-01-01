from fastapi import APIRouter
from .auth import router as auth
from .parts import router as parts
from .vehicles import router as vehicles
from .fitments import router as fitments
from .suppliers import router as suppliers
from .inventory import router as inventory
from .rfq import router as rfq
from .orders import router as orders
from .favorites import router as favorites
from .users import router as users
from .admin import router as admin
from .messages import router as messages
from .notifications import router as notifications
from .supplier_memory import router as supplier_memory
from .sms import router as sms
from .taxonomy import router as taxonomy
from .admin_content import router as admin_content, public_router as public_content
from .vehicle_services import router as vehicle_services
from .support import router as support
from .store_admin import router as store_admin
from .plugin_manager import router as plugin_manager
from .market import router as market
from .voice_search import router as voice_search
from .pricing import router as pricing
from .b2b_commerce import router as b2b_commerce
from .moderation import router as moderation
from .catalog_commerce import router as catalog_commerce
from .marketplace import router as marketplace
from .android_releases import router as android_releases
from .developer import router as developer
from .marketing import router as marketing
from .finance import router as finance
from .erp_integration import router as erp_integration
from .admin_menu import router as admin_menu, public_router as public_site_menu, site_admin_router as admin_site_menu
api_router=APIRouter(prefix='/api/v1')
api_router.include_router(auth);api_router.include_router(parts);api_router.include_router(vehicles);api_router.include_router(fitments);api_router.include_router(suppliers);api_router.include_router(inventory);api_router.include_router(rfq);api_router.include_router(orders);api_router.include_router(favorites);api_router.include_router(users);api_router.include_router(admin);api_router.include_router(messages);api_router.include_router(notifications);api_router.include_router(supplier_memory);api_router.include_router(sms)
@api_router.get('/health',tags=['System'])
async def health_check():return {'status':'ok','service':'auto-parts-platform','version':'4.1.0'}

api_router.include_router(taxonomy)
api_router.include_router(admin_content)
api_router.include_router(vehicle_services)

api_router.include_router(public_content)
api_router.include_router(support)
api_router.include_router(store_admin)
api_router.include_router(plugin_manager)
api_router.include_router(market)
api_router.include_router(voice_search)
api_router.include_router(pricing)
api_router.include_router(b2b_commerce)
api_router.include_router(moderation)
api_router.include_router(catalog_commerce)

api_router.include_router(marketplace)
api_router.include_router(android_releases)
api_router.include_router(developer)
api_router.include_router(marketing)
api_router.include_router(finance)
api_router.include_router(erp_integration)
api_router.include_router(admin_menu)
api_router.include_router(public_site_menu)
api_router.include_router(admin_site_menu)
