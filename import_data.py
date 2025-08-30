# -*- coding: utf-8 -*-
import json
import os
import re
from app import db, app
from models import Branch, Zone, Building, Floor, AssetType, SubAssetType, Asset, SubAsset

# أسماء ملفات حفظ البيانات
DATA_FILE = "inventory_data.json"
ASSET_TYPES_FILE = "asset_types_config.json"
SUB_ASSET_TYPES_FILE = "sub_asset_types_config.json"

# --- دوال مساعدة ---
def zone_label_to_code(label: str) -> str:
    m = re.search(r'(\d+)', label or "")
    return f"Z{int(m.group(1)):02d}" if m else ""

def sort_floors(floor_code):
    if floor_code == 'BLDG': return -1
    if floor_code == 'GF': return 0
    match = re.match(r'F(\d+)', floor_code)
    if match: return int(match.group(1))
    if floor_code == 'RT': return 100  # RT يأتي بعد جميع الأدوار
    return float('inf')

# --- استيراد البيانات الأولية ---
def import_initial_data():
    """استيراد البيانات الأولية من ملفات JSON إلى قاعدة البيانات"""
    with app.app_context():
        # استيراد أنواع الأصول الرئيسية
        import_asset_types()
        
        # استيراد أنواع الأصول الفرعية
        import_sub_asset_types()
        
        # استيراد بيانات الفروع والمناطق والمباني
        import_branch_data()
        
        # استيراد بيانات الجرد (إذا كانت موجودة)
        if os.path.exists(DATA_FILE):
            import_inventory_data()

def import_asset_types():
    """استيراد أنواع الأصول الرئيسية من ملف JSON"""
    if not os.path.exists(ASSET_TYPES_FILE):
        print(f"ملف {ASSET_TYPES_FILE} غير موجود")
        return
    
    try:
        with open(ASSET_TYPES_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
            asset_types = config.get("asset_types", {})
            
            for code, data in asset_types.items():
                asset_type = AssetType(
                    code=code,
                    name=data["name"],
                    description=data["description"],
                    coding="sequential",  # افتراضي
                    numbering=data["numbering"]
                )
                db.session.add(asset_type)
            
            db.session.commit()
            print(f"تم استيراد {len(asset_types)} من أنواع الأصول الرئيسية")
    except Exception as e:
        db.session.rollback()
        print(f"خطأ في استيراد أنواع الأصول الرئيسية: {e}")

def import_sub_asset_types():
    """استيراد أنواع الأصول الفرعية من ملف JSON"""
    if not os.path.exists(SUB_ASSET_TYPES_FILE):
        print(f"ملف {SUB_ASSET_TYPES_FILE} غير موجود")
        return
    
    try:
        with open(SUB_ASSET_TYPES_FILE, "r", encoding="utf-8") as f:
            sub_asset_types = json.load(f)
            
            for code, data in sub_asset_types.items():
                sub_asset_type = SubAssetType(
                    code=code,
                    name=data["name"],
                    description=data["description"]
                )
                db.session.add(sub_asset_type)
            
            db.session.commit()
            print(f"تم استيراد {len(sub_asset_types)} من أنواع الأصول الفرعية")
    except Exception as e:
        db.session.rollback()
        print(f"خطأ في استيراد أنواع الأصول الفرعية: {e}")

def import_branch_data():
    """استيراد بيانات الفروع والمناطق والمباني من BRANCH_DATA"""
    try:
        # استيراد بيانات الفروع والمناطق والمباني من ملف منفصل
        from branch_data import BRANCH_DATA
        branch_data_dict = BRANCH_DATA
        
        # إضافة الفروع والمناطق والمباني إلى قاعدة البيانات
        for branch_name, branch_info in branch_data_dict.items():
            branch = Branch(name=branch_name, code=branch_info["code"])
            db.session.add(branch)
            db.session.flush()  # للحصول على معرف الفرع
            
            for zone_name, buildings in branch_info["zones"].items():
                zone_code = zone_label_to_code(zone_name)
                zone = Zone(name=zone_name, code=zone_code, branch_id=branch.id)
                db.session.add(zone)
                db.session.flush()  # للحصول على معرف المنطقة
                
                for building_name, building_code in buildings.items():
                    building = Building(name=building_name, code=building_code, zone_id=zone.id)
                    db.session.add(building)
                    db.session.flush()  # للحصول على معرف المبنى
                    
                    # إضافة الأدوار الافتراضية لكل مبنى
                    floors = [
                        {"code": "BLDG", "name": "المبنى بالكامل"},
                        {"code": "GF", "name": "الدور الأرضي"},
                        {"code": "F1", "name": "الدور الأول"},
                        {"code": "F2", "name": "الدور الثاني"},
                        {"code": "RT", "name": "السطح"}
                    ]
                    
                    for floor_data in floors:
                        floor = Floor(
                            code=floor_data["code"],
                            name=floor_data["name"],
                            building_id=building.id
                        )
                        db.session.add(floor)
        
        db.session.commit()
        print("تم استيراد بيانات الفروع والمناطق والمباني بنجاح")
    except Exception as e:
        db.session.rollback()
        print(f"خطأ في استيراد بيانات الفروع والمناطق والمباني: {e}")

def import_inventory_data():
    """استيراد بيانات الجرد من ملف JSON"""
    if not os.path.exists(DATA_FILE):
        print(f"ملف {DATA_FILE} غير موجود")
        return
    
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            inventory_data = json.load(f)
            
            for key, floor_data in inventory_data.items():
                # استخراج معلومات الدور
                branch_name, zone_code, building_name, building_code, floor_code = floor_data["info"]
                
                # البحث عن المبنى في قاعدة البيانات
                building = Building.query.filter_by(code=building_code).first()
                if not building:
                    print(f"المبنى {building_code} غير موجود في قاعدة البيانات")
                    continue
                
                # البحث عن الدور في قاعدة البيانات
                floor = Floor.query.filter_by(code=floor_code, building_id=building.id).first()
                if not floor:
                    print(f"الدور {floor_code} غير موجود في المبنى {building_code}")
                    continue
                
                # استيراد الأصول
                assets = floor_data.get("assets", {})
                other_details = floor_data.get("other_details", {})
                rom_details = floor_data.get("rom_details", {})
                
                for asset_type_code, count in assets.items():
                    # البحث عن نوع الأصل في قاعدة البيانات
                    asset_type = AssetType.query.filter_by(code=asset_type_code).first()
                    if not asset_type:
                        print(f"نوع الأصل {asset_type_code} غير موجود في قاعدة البيانات")
                        continue
                    
                    # إضافة الأصول
                    if asset_type_code == "ROM":
                        # إضافة أصول ROM مع تفاصيلها
                        for i in range(count):
                            asset_code = f"{asset_type_code}{i+1:02d}"
                            full_code = f"{building.zone.branch.code}-{building.zone.code}-{building.code}-{floor.code}-{asset_code}"
                            
                            # الحصول على تفاصيل ROM
                            rom_detail = rom_details.get(asset_code, {"type": "CLR", "desc": ""})
                            
                            asset = Asset(
                                code=full_code,
                                description=rom_detail.get("desc", ""),
                                status="active",
                                asset_type_id=asset_type.id,
                                floor_id=floor.id,
                                room_type=rom_detail.get("type")
                            )
                            db.session.add(asset)
                    else:
                        # إضافة الأصول الأخرى
                        for i in range(count):
                            asset_code = f"{asset_type_code}{i+1:02d}"
                            full_code = f"{building.zone.branch.code}-{building.zone.code}-{building.code}-{floor.code}-{asset_code}"
                            
                            # الحصول على تفاصيل الأصل
                            detail = other_details.get(asset_code, "")
                            description = ""
                            status = "active"
                            
                            if isinstance(detail, dict):
                                description = detail.get("desc", "")
                                status = detail.get("status", "active")
                            else:
                                description = detail
                            
                            asset = Asset(
                                code=full_code,
                                description=description,
                                status=status,
                                asset_type_id=asset_type.id,
                                floor_id=floor.id
                            )
                            db.session.add(asset)
                
                # استيراد الأصول الفرعية
                sub_assets_data = floor_data.get("sub_assets", {})
                for room_code, room_sub_assets in sub_assets_data.items():
                    # البحث عن الغرفة (الأصل الرئيسي) في قاعدة البيانات
                    full_room_code = f"{building.zone.branch.code}-{building.zone.code}-{building.code}-{floor.code}-{room_code}"
                    room = Asset.query.filter_by(code=full_room_code).first()
                    if not room:
                        print(f"الغرفة {full_room_code} غير موجودة في قاعدة البيانات")
                        continue
                    
                    for sub_code, sub_details in room_sub_assets.items():
                        sub_type_code = sub_details.get("type", "")
                        sub_desc = sub_details.get("desc", "")
                        
                        # البحث عن نوع الأصل الفرعي في قاعدة البيانات
                        sub_asset_type = SubAssetType.query.filter_by(code=sub_type_code).first()
                        if not sub_asset_type:
                            print(f"نوع الأصل الفرعي {sub_type_code} غير موجود في قاعدة البيانات")
                            continue
                        
                        # إضافة الأصل الفرعي
                        full_sub_code = f"{full_room_code}-{sub_code}"
                        sub_asset = SubAsset(
                            code=full_sub_code,
                            description=sub_desc,
                            status="active",
                            asset_id=room.id,
                            sub_asset_type_id=sub_asset_type.id
                        )
                        db.session.add(sub_asset)
            
            db.session.commit()
            print("تم استيراد بيانات الجرد بنجاح")
    except Exception as e:
        db.session.rollback()
        print(f"خطأ في استيراد بيانات الجرد: {e}")

# --- تشغيل الاستيراد ---
if __name__ == "__main__":
    import_initial_data()