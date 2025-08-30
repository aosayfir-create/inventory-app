# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, send_file, make_response
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField
from wtforms.validators import DataRequired
import os
import json
from datetime import datetime
import re
import pandas as pd
from io import BytesIO
import tempfile

# استيراد النماذج وقاعدة البيانات
from models import db, User, Role, Branch, Zone, Building, Floor, AssetType, SubAssetType, Asset, SubAsset

# إنشاء تطبيق Flask
app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
# تحديد مسار قاعدة البيانات
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'instance', 'inventory.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# تهيئة قاعدة البيانات مع التطبيق
db.init_app(app)

# إعداد نظام تسجيل الدخول
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# أسماء ملفات حفظ البيانات
DATA_FILE = "inventory_data.json"
ASSET_TYPES_FILE = "asset_types_config.json"
SUB_ASSET_TYPES_FILE = "sub_asset_types_config.json"

# --- دوال مساعدة ---
def zone_label_to_code(label: str) -> str:
    m = re.search(r'(\d+)', label or "")
    return f"Z{int(m.group(1)):02d}" if m else ""

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- الصفحات الرئيسية ---
@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

# تعريف نموذج تسجيل الدخول
class LoginForm(FlaskForm):
    username = StringField('اسم المستخدم', validators=[DataRequired()])
    password = PasswordField('كلمة المرور', validators=[DataRequired()])
    remember = BooleanField('تذكرني')
    submit = SubmitField('تسجيل الدخول')

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        username = form.username.data
        password = form.password.data
        
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user, remember=form.remember.data)
            return redirect(url_for('dashboard'))
        
        flash('اسم المستخدم أو كلمة المرور غير صحيحة')
    
    return render_template('login.html', form=form)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    # إحصائيات عامة
    total_assets = Asset.query.count()
    total_buildings = Building.query.count()
    
    # توزيع الأصول حسب النوع
    asset_types = AssetType.query.all()
    asset_distribution = []
    for asset_type in asset_types:
        count = Asset.query.filter_by(asset_type_id=asset_type.id).count()
        if count > 0:
            asset_distribution.append({
                'name': asset_type.name,
                'count': count
            })
    
    # أكثر 5 مبانٍ تحتوي على أصول
    top_buildings = db.session.query(
        Building.name, db.func.count(Asset.id).label('asset_count')
    ).select_from(Building).join(Floor).join(Asset).group_by(Building.id).order_by(db.desc('asset_count')).limit(5).all()
    
    # الفروع والمناطق للفلترة
    branches = Branch.query.all()
    
    return render_template('dashboard.html', 
                           total_assets=total_assets,
                           total_buildings=total_buildings,
                           asset_distribution=asset_distribution,
                           top_buildings=top_buildings,
                           branches=branches)

@app.route('/inventory')
@login_required
def inventory():
    branches = Branch.query.all()
    asset_types = AssetType.query.all()
    return render_template('inventory.html', branches=branches, asset_types=asset_types)

@app.route('/sub_assets')
@login_required
def sub_assets():
    buildings = Building.query.all()
    sub_asset_types = SubAssetType.query.all()
    return render_template('sub_assets.html', buildings=buildings, sub_asset_types=sub_asset_types)

@app.route('/assets')
@login_required
def assets():
    # استخراج معلمات الفلترة من الطلب
    branch_code = request.args.get('branch')
    zone_code = request.args.get('zone')
    building_code = request.args.get('building')
    asset_type_code = request.args.get('asset_type')
    floor_id = request.args.get('floor')
    status = request.args.get('status')
    search_code = request.args.get('search_code')
    search_description = request.args.get('search_description')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    
    # استعلام الأصول مع تطبيق الفلاتر
    assets_query = Asset.query.join(Floor).join(Building).join(Zone).join(Branch).join(AssetType)
    
    # تطبيق الفلاتر إذا تم تحديدها
    if asset_type_code:
        assets_query = assets_query.filter(AssetType.code == asset_type_code)
    
    if building_code:
        # التحقق إذا كان building_code هو ID أم code
        if building_code.isdigit():
            assets_query = assets_query.filter(Building.id == int(building_code))
        else:
            assets_query = assets_query.filter(Building.code == building_code)
    elif zone_code:
        assets_query = assets_query.filter(Zone.code == zone_code)
    elif branch_code:
        assets_query = assets_query.filter(Branch.code == branch_code)
    
    # فلترة حسب الطابق
    if floor_id:
        assets_query = assets_query.filter(Floor.id == floor_id)
    
    # فلترة حسب الحالة
    if status:
        assets_query = assets_query.filter(Asset.status == status)
    
    # البحث في الكود
    if search_code:
        assets_query = assets_query.filter(Asset.code.contains(search_code))
    
    # البحث في الوصف
    if search_description:
        assets_query = assets_query.filter(Asset.description.contains(search_description))
    
    # فلترة حسب تاريخ الإنشاء
    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d')
            assets_query = assets_query.filter(Asset.created_at >= date_from_obj)
        except ValueError:
            pass
    
    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d')
            # إضافة يوم واحد للتاريخ النهائي لتشمل اليوم كاملاً
            from datetime import timedelta
            date_to_obj = date_to_obj + timedelta(days=1)
            assets_query = assets_query.filter(Asset.created_at < date_to_obj)
        except ValueError:
            pass
    
    # ترتيب النتائج حسب تاريخ الإنشاء (الأحدث أولاً)
    assets_query = assets_query.order_by(Asset.created_at.desc())
    
    # تنفيذ الاستعلام
    assets = assets_query.all()
    
    # جلب البيانات اللازمة للفلاتر
    branches = Branch.query.all()
    zones = Zone.query.all()
    buildings = Building.query.all()
    floors = Floor.query.all()
    asset_types = AssetType.query.all()
    
    return render_template('assets.html', 
                           assets=assets,
                           branches=branches,
                           zones=zones,
                           buildings=buildings,
                           floors=floors,
                           asset_types=asset_types)

@app.route('/settings')
@login_required
def settings():
    if not current_user.is_admin:
        flash('ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect(url_for('dashboard'))
    
    asset_types = AssetType.query.all()
    sub_asset_types = SubAssetType.query.all()
    branches = Branch.query.all()
    zones = Zone.query.all()
    buildings = Building.query.all()
    floors = Floor.query.all()
    return render_template('settings.html', 
                         asset_types=asset_types, 
                         sub_asset_types=sub_asset_types,
                         branches=branches,
                         zones=zones,
                         buildings=buildings,
                         floors=floors)

@app.route('/users')
@login_required
def users():
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        flash('ليس لديك صلاحية للوصول إلى هذه الصفحة')
        return redirect(url_for('dashboard'))
    
    users = User.query.all()
    roles = Role.query.all()
    branches = Branch.query.all()
    return render_template('users.html', 
                         users=users,
                         roles=roles,
                         branches=branches)

# --- واجهات برمجة التطبيق (API) ---
@app.route('/api/zones/<branch_code>')
def get_zones(branch_code):
    branch = Branch.query.filter_by(code=branch_code).first()
    if not branch:
        return jsonify([])
    
    zones = Zone.query.filter_by(branch_id=branch.id).all()
    return jsonify([{'code': zone.code, 'name': zone.name} for zone in zones])

@app.route('/api/buildings/<zone_code>')
def get_buildings(zone_code):
    zone = Zone.query.filter_by(code=zone_code).first()
    if not zone:
        return jsonify([])
    
    buildings = Building.query.filter_by(zone_id=zone.id).all()
    return jsonify([{'code': building.code, 'name': building.name} for building in buildings])

@app.route('/api/floors/<building_code>')
def get_floors(building_code):
    building = Building.query.filter_by(code=building_code).first()
    if not building:
        return jsonify([])
    
    floors = Floor.query.filter_by(building_id=building.id).all()
    return jsonify([{'code': floor.code, 'name': floor.name} for floor in floors])

@app.route('/api/assets/<floor_id>')
def get_assets(floor_id):
    assets = Asset.query.filter_by(floor_id=floor_id).all()
    return jsonify([{
        'id': asset.id,
        'code': asset.code,
        'type': asset.asset_type.code,
        'description': asset.description,
        'status': asset.status
    } for asset in assets])

@app.route('/api/kpi')
def get_kpi():
    """إرجاع مؤشرات الأداء الرئيسية للوحة الإحصائيات"""
    # الحصول على معاملات الفلترة
    branch_id = request.args.get('branch_id')
    zone_id = request.args.get('zone_id')
    
    # بناء الاستعلام الأساسي
    assets_query = Asset.query
    buildings_query = Building.query
    
    # تطبيق الفلاتر
    if branch_id:
        # فلترة الأصول حسب الفرع
        assets_query = assets_query.join(Floor).join(Building).join(Zone).filter(Zone.branch_id == branch_id)
        buildings_query = buildings_query.join(Zone).filter(Zone.branch_id == branch_id)
        
    if zone_id:
        # فلترة الأصول حسب المنطقة
        assets_query = assets_query.join(Floor).join(Building).filter(Building.zone_id == zone_id)
        buildings_query = buildings_query.filter(Building.zone_id == zone_id)
    
    # حساب الإحصائيات
    total_assets = assets_query.count()
    total_buildings = buildings_query.count()
    total_branches = Branch.query.count()
    total_zones = Zone.query.count()
    total_floors = Floor.query.count()
    total_sub_assets = SubAsset.query.count()
    
    return jsonify({
        'total_assets': total_assets,
        'total_buildings': total_buildings,
        'total_branches': total_branches,
        'total_zones': total_zones,
        'total_floors': total_floors,
        'total_sub_assets': total_sub_assets
    })

@app.route('/api/zones')
def get_zones_api():
    """إرجاع المناطق حسب الفرع"""
    branch_id = request.args.get('branch_id')
    if branch_id:
        zones = Zone.query.filter_by(branch_id=branch_id).all()
    else:
        zones = Zone.query.all()
    
    return jsonify([{
        'id': zone.id,
        'name': zone.name,
        'code': zone.code
    } for zone in zones])

@app.route('/api/asset-distribution')
def get_asset_distribution():
    """إرجاع توزيع الأصول حسب النوع"""
    # الحصول على معاملات الفلترة
    branch_id = request.args.get('branch_id')
    zone_id = request.args.get('zone_id')
    
    asset_types = AssetType.query.all()
    distribution = []
    
    for asset_type in asset_types:
        # بناء الاستعلام مع الفلاتر
        assets_query = Asset.query.filter_by(asset_type_id=asset_type.id)
        
        if branch_id:
            assets_query = assets_query.join(Floor).join(Building).join(Zone).filter(Zone.branch_id == branch_id)
            
        if zone_id:
            assets_query = assets_query.join(Floor).join(Building).filter(Building.zone_id == zone_id)
        
        count = assets_query.count()
        if count > 0:
            distribution.append({
                'name': asset_type.code,  # استخدام الكود بدلاً من الاسم
                'count': count
            })
    
    return jsonify(distribution)

# --- API لإدارة أنواع الأصول ---
@app.route('/api/asset-types', methods=['GET'])
@login_required
def get_asset_types_api():
    """الحصول على قائمة أنواع الأصول"""
    asset_types = AssetType.query.all()
    return jsonify([{
        'id': asset_type.id,
        'code': asset_type.code,
        'name': asset_type.name,
        'description': asset_type.description
    } for asset_type in asset_types])

@app.route('/api/asset-types', methods=['POST'])
@login_required
def create_asset_type():
    """إنشاء نوع أصل جديد"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لإضافة أنواع الأصول'}), 403
    
    try:
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'}), 400
        
        # التحقق من عدم وجود الكود مسبقاً
        existing = AssetType.query.filter_by(code=data['code']).first()
        if existing:
            return jsonify({'success': False, 'message': 'هذا الكود موجود مسبقاً'}), 400
        
        # إنشاء نوع الأصل الجديد
        asset_type = AssetType(
            code=data['code'],
            name=data['name'],
            description=data.get('description', '')
        )
        
        db.session.add(asset_type)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة نوع الأصل بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في إضافة نوع الأصل: {str(e)}'}), 500

@app.route('/api/asset-types/<int:asset_type_id>', methods=['GET'])
@login_required
def get_asset_type(asset_type_id):
    """الحصول على بيانات نوع أصل رئيسي واحد"""
    try:
        asset_type = AssetType.query.get_or_404(asset_type_id)
        return jsonify({
            'success': True,
            'asset_type': {
                'id': asset_type.id,
                'code': asset_type.code,
                'name': asset_type.name,
                'numbering': asset_type.numbering,
                'description': asset_type.description
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/asset-types/<int:asset_type_id>', methods=['PUT'])
@login_required
def update_asset_type(asset_type_id):
    """تحديث نوع أصل موجود"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتعديل أنواع الأصول'}), 403
    
    try:
        asset_type = AssetType.query.get_or_404(asset_type_id)
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'}), 400
        
        # التحقق من عدم وجود الكود مسبقاً (باستثناء النوع الحالي)
        existing = AssetType.query.filter(AssetType.code == data['code'], AssetType.id != asset_type_id).first()
        if existing:
            return jsonify({'success': False, 'message': 'هذا الكود موجود مسبقاً'}), 400
        
        # تحديث البيانات
        asset_type.code = data['code']
        asset_type.name = data['name']
        asset_type.description = data.get('description', '')
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث نوع الأصل بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في تحديث نوع الأصل: {str(e)}'}), 500

@app.route('/api/asset-types/<int:asset_type_id>', methods=['DELETE'])
@login_required
def delete_asset_type(asset_type_id):
    """حذف نوع أصل"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لحذف أنواع الأصول'}), 403
    
    try:
        asset_type = AssetType.query.get_or_404(asset_type_id)
        
        # التحقق من عدم وجود أصول مرتبطة بهذا النوع
        assets_count = Asset.query.filter_by(asset_type_id=asset_type_id).count()
        if assets_count > 0:
            return jsonify({'success': False, 'message': f'لا يمكن حذف هذا النوع لأنه مرتبط بـ {assets_count} أصل'}), 400
        
        db.session.delete(asset_type)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف نوع الأصل بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في حذف نوع الأصل: {str(e)}'}), 500

# --- API لإدارة أنواع الأصول الفرعية ---
@app.route('/api/sub-asset-types', methods=['GET'])
@login_required
def get_sub_asset_types_api():
    """الحصول على قائمة أنواع الأصول الفرعية"""
    sub_asset_types = SubAssetType.query.all()
    return jsonify([{
        'id': sub_asset_type.id,
        'code': sub_asset_type.code,
        'name': sub_asset_type.name,
        'description': sub_asset_type.description
    } for sub_asset_type in sub_asset_types])

@app.route('/api/sub-asset-types', methods=['POST'])
@login_required
def create_sub_asset_type():
    """إنشاء نوع أصل فرعي جديد"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لإضافة أنواع الأصول الفرعية'}), 403
    
    try:
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'}), 400
        
        # التحقق من عدم وجود الكود مسبقاً
        existing = SubAssetType.query.filter_by(code=data['code']).first()
        if existing:
            return jsonify({'success': False, 'message': 'هذا الكود موجود مسبقاً'}), 400
        
        # إنشاء نوع الأصل الفرعي الجديد
        sub_asset_type = SubAssetType(
            code=data['code'],
            name=data['name'],
            description=data.get('description', '')
        )
        
        db.session.add(sub_asset_type)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة نوع الأصل الفرعي بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في إضافة نوع الأصل الفرعي: {str(e)}'}), 500

@app.route('/api/sub-asset-types/<int:sub_asset_type_id>', methods=['GET'])
@login_required
def get_sub_asset_type(sub_asset_type_id):
    """الحصول على بيانات نوع أصل فرعي واحد"""
    try:
        sub_asset_type = SubAssetType.query.get_or_404(sub_asset_type_id)
        return jsonify({
            'success': True,
            'sub_asset_type': {
                'id': sub_asset_type.id,
                'code': sub_asset_type.code,
                'name': sub_asset_type.name,
                'description': sub_asset_type.description
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/sub-asset-types/<int:sub_asset_type_id>', methods=['PUT'])
@login_required
def update_sub_asset_type(sub_asset_type_id):
    """تحديث نوع أصل فرعي موجود"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتعديل أنواع الأصول الفرعية'}), 403
    
    try:
        sub_asset_type = SubAssetType.query.get_or_404(sub_asset_type_id)
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'}), 400
        
        # التحقق من عدم وجود الكود مسبقاً (باستثناء النوع الحالي)
        existing = SubAssetType.query.filter(SubAssetType.code == data['code'], SubAssetType.id != sub_asset_type_id).first()
        if existing:
            return jsonify({'success': False, 'message': 'هذا الكود موجود مسبقاً'}), 400
        
        # تحديث البيانات
        sub_asset_type.code = data['code']
        sub_asset_type.name = data['name']
        sub_asset_type.description = data.get('description', '')
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث نوع الأصل الفرعي بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في تحديث نوع الأصل الفرعي: {str(e)}'}), 500

@app.route('/api/sub-asset-types/<int:sub_asset_type_id>', methods=['DELETE'])
@login_required
def delete_sub_asset_type(sub_asset_type_id):
    """حذف نوع أصل فرعي"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لحذف أنواع الأصول الفرعية'}), 403
    
    try:
        sub_asset_type = SubAssetType.query.get_or_404(sub_asset_type_id)
        
        # التحقق من عدم وجود أصول فرعية مرتبطة بهذا النوع
        sub_assets_count = SubAsset.query.filter_by(sub_asset_type_id=sub_asset_type_id).count()
        if sub_assets_count > 0:
            return jsonify({'success': False, 'message': f'لا يمكن حذف هذا النوع لأنه مرتبط بـ {sub_assets_count} أصل فرعي'}), 400
        
        db.session.delete(sub_asset_type)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف نوع الأصل الفرعي بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في حذف نوع الأصل الفرعي: {str(e)}'}), 500

# --- API لإدارة الفروع ---
@app.route('/api/branches', methods=['GET'])
@login_required
def get_branches_api():
    """الحصول على قائمة الفروع"""
    branches = Branch.query.all()
    return jsonify([{
        'id': branch.id,
        'code': branch.code,
        'name': branch.name
    } for branch in branches])

@app.route('/api/branches', methods=['POST'])
@login_required
def create_branch():
    """إضافة فرع جديد"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'})
        
        # التحقق من عدم وجود فرع بنفس الكود
        existing_branch = Branch.query.filter_by(code=data['code']).first()
        if existing_branch:
            return jsonify({'success': False, 'message': 'يوجد فرع بنفس الكود مسبقاً'})
        
        # إنشاء الفرع الجديد
        branch = Branch(
            code=data['code'],
            name=data['name']
        )
        
        db.session.add(branch)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة الفرع بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء إضافة الفرع'})

@app.route('/api/branches/<int:branch_id>', methods=['PUT'])
@login_required
def update_branch(branch_id):
    """تحديث فرع"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        branch = Branch.query.get_or_404(branch_id)
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name'):
            return jsonify({'success': False, 'message': 'الكود والاسم مطلوبان'})
        
        # التحقق من عدم وجود فرع آخر بنفس الكود
        existing_branch = Branch.query.filter_by(code=data['code']).filter(Branch.id != branch_id).first()
        if existing_branch:
            return jsonify({'success': False, 'message': 'يوجد فرع آخر بنفس الكود'})
        
        # تحديث البيانات
        branch.code = data['code']
        branch.name = data['name']
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث الفرع بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء تحديث الفرع'})

@app.route('/api/branches/<int:branch_id>', methods=['DELETE'])
@login_required
def delete_branch(branch_id):
    """حذف فرع"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        branch = Branch.query.get_or_404(branch_id)
        
        # التحقق من عدم وجود مناطق مرتبطة بالفرع
        zones_count = Zone.query.filter_by(branch_id=branch_id).count()
        if zones_count > 0:
            return jsonify({'success': False, 'message': 'لا يمكن حذف الفرع لوجود مناطق مرتبطة به'})
        
        db.session.delete(branch)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف الفرع بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء حذف الفرع'})

# --- API لإدارة المناطق ---
@app.route('/api/zones-management', methods=['GET'])
@login_required
def get_zones_management_api():
    """الحصول على قائمة المناطق مع معلومات الفروع"""
    zones = Zone.query.join(Branch).all()
    return jsonify([{
        'id': zone.id,
        'code': zone.code,
        'name': zone.name,
        'branch_id': zone.branch_id,
        'branch_name': zone.branch.name
    } for zone in zones])

@app.route('/api/zones-management', methods=['POST'])
@login_required
def create_zone():
    """إضافة منطقة جديدة"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('branch_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والفرع مطلوبان'})
        
        # التحقق من وجود الفرع
        branch = Branch.query.get(data['branch_id'])
        if not branch:
            return jsonify({'success': False, 'message': 'الفرع المحدد غير موجود'})
        
        # التحقق من عدم وجود منطقة بنفس الكود في نفس الفرع
        existing_zone = Zone.query.filter_by(code=data['code'], branch_id=data['branch_id']).first()
        if existing_zone:
            return jsonify({'success': False, 'message': 'توجد منطقة بنفس الكود في هذا الفرع مسبقاً'})
        
        # إنشاء المنطقة الجديدة
        zone = Zone(
            code=data['code'],
            name=data['name'],
            branch_id=data['branch_id']
        )
        
        db.session.add(zone)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة المنطقة بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء إضافة المنطقة'})

@app.route('/api/zones-management/<int:zone_id>', methods=['PUT'])
@login_required
def update_zone(zone_id):
    """تحديث منطقة"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        zone = Zone.query.get_or_404(zone_id)
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('branch_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والفرع مطلوبان'})
        
        # التحقق من وجود الفرع
        branch = Branch.query.get(data['branch_id'])
        if not branch:
            return jsonify({'success': False, 'message': 'الفرع المحدد غير موجود'})
        
        # التحقق من عدم وجود منطقة أخرى بنفس الكود في نفس الفرع
        existing_zone = Zone.query.filter_by(code=data['code'], branch_id=data['branch_id']).filter(Zone.id != zone_id).first()
        if existing_zone:
            return jsonify({'success': False, 'message': 'توجد منطقة أخرى بنفس الكود في هذا الفرع'})
        
        # تحديث البيانات
        zone.code = data['code']
        zone.name = data['name']
        zone.branch_id = data['branch_id']
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث المنطقة بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء تحديث المنطقة'})

@app.route('/api/zones-management/<int:zone_id>', methods=['DELETE'])
@login_required
def delete_zone(zone_id):
    """حذف منطقة"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        zone = Zone.query.get_or_404(zone_id)
        
        # التحقق من عدم وجود مباني مرتبطة بالمنطقة
        buildings_count = Building.query.filter_by(zone_id=zone_id).count()
        if buildings_count > 0:
            return jsonify({'success': False, 'message': 'لا يمكن حذف المنطقة لوجود مباني مرتبطة بها'})
        
        db.session.delete(zone)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف المنطقة بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء حذف المنطقة'})

# --- API لإدارة المباني ---
@app.route('/api/buildings-management', methods=['GET'])
@login_required
def get_buildings_management_api():
    """الحصول على قائمة المباني مع معلومات المناطق والفروع"""
    buildings = Building.query.join(Zone).join(Branch).all()
    return jsonify([{
        'id': building.id,
        'code': building.code,
        'name': building.name,
        'zone_id': building.zone_id,
        'zone_name': building.zone.name,
        'branch_name': building.zone.branch.name
    } for building in buildings])

@app.route('/api/buildings-management', methods=['POST'])
@login_required
def create_building():
    """إضافة مبنى جديد"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('zone_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والمنطقة مطلوبان'})
        
        # التحقق من وجود المنطقة
        zone = Zone.query.get(data['zone_id'])
        if not zone:
            return jsonify({'success': False, 'message': 'المنطقة المحددة غير موجودة'})
        
        # التحقق من عدم وجود مبنى بنفس الكود
        existing_building = Building.query.filter_by(code=data['code']).first()
        if existing_building:
            return jsonify({'success': False, 'message': 'يوجد مبنى بنفس الكود مسبقاً'})
        
        # إنشاء المبنى الجديد
        building = Building(
            code=data['code'],
            name=data['name'],
            zone_id=data['zone_id']
        )
        
        db.session.add(building)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة المبنى بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء إضافة المبنى'})

@app.route('/api/buildings-management/<int:building_id>', methods=['PUT'])
@login_required
def update_building(building_id):
    """تحديث مبنى"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        building = Building.query.get_or_404(building_id)
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('zone_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والمنطقة مطلوبان'})
        
        # التحقق من وجود المنطقة
        zone = Zone.query.get(data['zone_id'])
        if not zone:
            return jsonify({'success': False, 'message': 'المنطقة المحددة غير موجودة'})
        
        # التحقق من عدم وجود مبنى آخر بنفس الكود
        existing_building = Building.query.filter_by(code=data['code']).filter(Building.id != building_id).first()
        if existing_building:
            return jsonify({'success': False, 'message': 'يوجد مبنى آخر بنفس الكود'})
        
        # تحديث البيانات
        building.code = data['code']
        building.name = data['name']
        building.zone_id = data['zone_id']
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث المبنى بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء تحديث المبنى'})

@app.route('/api/buildings-management/<int:building_id>', methods=['DELETE'])
@login_required
def delete_building(building_id):
    """حذف مبنى"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        building = Building.query.get_or_404(building_id)
        
        # التحقق من عدم وجود طوابق مرتبطة بالمبنى
        floors_count = Floor.query.filter_by(building_id=building_id).count()
        if floors_count > 0:
            return jsonify({'success': False, 'message': 'لا يمكن حذف المبنى لوجود طوابق مرتبطة به'})
        
        db.session.delete(building)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف المبنى بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء حذف المبنى'})

# --- API لإدارة الطوابق ---
@app.route('/api/floors-management', methods=['GET'])
@login_required
def get_floors_management_api():
    """الحصول على قائمة الطوابق مع معلومات المباني"""
    floors = Floor.query.join(Building).join(Zone).join(Branch).all()
    return jsonify([{
        'id': floor.id,
        'code': floor.code,
        'name': floor.name,
        'building_id': floor.building_id,
        'building_name': floor.building.name,
        'zone_name': floor.building.zone.name,
        'branch_name': floor.building.zone.branch.name
    } for floor in floors])

@app.route('/api/floors-management', methods=['POST'])
@login_required
def create_floor():
    """إضافة طابق جديد"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('building_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والمبنى مطلوبان'})
        
        # التحقق من وجود المبنى
        building = Building.query.get(data['building_id'])
        if not building:
            return jsonify({'success': False, 'message': 'المبنى المحدد غير موجود'})
        
        # التحقق من عدم وجود طابق بنفس الكود في نفس المبنى
        existing_floor = Floor.query.filter_by(code=data['code'], building_id=data['building_id']).first()
        if existing_floor:
            return jsonify({'success': False, 'message': 'يوجد طابق بنفس الكود في هذا المبنى مسبقاً'})
        
        # إنشاء الطابق الجديد
        floor = Floor(
            code=data['code'],
            name=data['name'],
            building_id=data['building_id']
        )
        
        db.session.add(floor)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إضافة الطابق بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء إضافة الطابق'})

@app.route('/api/floors-management/<int:floor_id>', methods=['PUT'])
@login_required
def update_floor(floor_id):
    """تحديث طابق"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        floor = Floor.query.get_or_404(floor_id)
        data = request.get_json()
        
        # التحقق من صحة البيانات
        if not data.get('code') or not data.get('name') or not data.get('building_id'):
            return jsonify({'success': False, 'message': 'الكود والاسم والمبنى مطلوبان'})
        
        # التحقق من وجود المبنى
        building = Building.query.get(data['building_id'])
        if not building:
            return jsonify({'success': False, 'message': 'المبنى المحدد غير موجود'})
        
        # التحقق من عدم وجود طابق آخر بنفس الكود في نفس المبنى
        existing_floor = Floor.query.filter_by(code=data['code'], building_id=data['building_id']).filter(Floor.id != floor_id).first()
        if existing_floor:
            return jsonify({'success': False, 'message': 'يوجد طابق آخر بنفس الكود في هذا المبنى'})
        
        # تحديث البيانات
        floor.code = data['code']
        floor.name = data['name']
        floor.building_id = data['building_id']
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث الطابق بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء تحديث الطابق'})

@app.route('/api/floors-management/<int:floor_id>', methods=['DELETE'])
@login_required
def delete_floor(floor_id):
    """حذف طابق"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية لتنفيذ هذا الإجراء'})
    
    try:
        floor = Floor.query.get_or_404(floor_id)
        
        # التحقق من عدم وجود أصول مرتبطة بالطابق
        assets_count = Asset.query.filter_by(floor_id=floor_id).count()
        if assets_count > 0:
            return jsonify({'success': False, 'message': 'لا يمكن حذف الطابق لوجود أصول مرتبطة به'})
        
        db.session.delete(floor)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف الطابق بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'حدث خطأ أثناء حذف الطابق'})

@app.route('/api/top-buildings')
def get_top_buildings():
    """إرجاع أكثر 5 مبانٍ تحتوي على أصول"""
    # الحصول على معاملات الفلترة
    branch_id = request.args.get('branch_id')
    zone_id = request.args.get('zone_id')
    
    # بناء الاستعلام الأساسي
    query = db.session.query(
        Building.code, Building.name, db.func.count(Asset.id).label('asset_count')
    ).select_from(Building).join(Floor).join(Asset)
    
    # تطبيق الفلاتر
    if branch_id:
        query = query.join(Zone).filter(Zone.branch_id == branch_id)
        
    if zone_id:
        query = query.filter(Building.zone_id == zone_id)
    
    # تجميع وترتيب النتائج
    top_buildings = query.group_by(Building.id).order_by(db.desc('asset_count')).limit(5).all()
    
    return jsonify([{
        'name': f"{building.code} - {building.name}",
        'count': building.asset_count
    } for building in top_buildings])

# --- وظائف التصدير والاستيراد ---
@app.route('/export/assets')
@login_required
def export_assets():
    """تصدير الأصول إلى ملف Excel"""
    try:
        # استخراج معلمات الفلترة من الطلب
        branch_code = request.args.get('branch')
        zone_code = request.args.get('zone')
        building_code = request.args.get('building')
        asset_type_code = request.args.get('asset_type')
        floor_code = request.args.get('floor')
        status = request.args.get('status')
        search_code = request.args.get('search_code')
        search_description = request.args.get('search_description')
        date_from = request.args.get('date_from')
        date_to = request.args.get('date_to')
        
        # استعلام الأصول مع تطبيق الفلاتر
        assets_query = Asset.query.join(AssetType).join(Floor).join(Building).join(Zone).join(Branch)
        
        # تطبيق الفلاتر الأساسية
        if asset_type_code:
            assets_query = assets_query.filter(AssetType.code == asset_type_code)
        if building_code:
            assets_query = assets_query.filter(Building.code == building_code)
        elif zone_code:
            assets_query = assets_query.filter(Zone.code == zone_code)
        elif branch_code:
            assets_query = assets_query.filter(Branch.code == branch_code)
        
        # تطبيق الفلاتر المتقدمة
        if floor_code:
            assets_query = assets_query.filter(Floor.code == floor_code)
        if status:
            assets_query = assets_query.filter(Asset.status == status)
        if search_code:
            assets_query = assets_query.filter(Asset.code.contains(search_code))
        if search_description:
            assets_query = assets_query.filter(Asset.description.contains(search_description))
        if date_from:
            try:
                date_from_obj = datetime.strptime(date_from, '%Y-%m-%d')
                assets_query = assets_query.filter(Asset.created_at >= date_from_obj)
            except ValueError:
                pass
        if date_to:
            try:
                date_to_obj = datetime.strptime(date_to, '%Y-%m-%d')
                assets_query = assets_query.filter(Asset.created_at <= date_to_obj)
            except ValueError:
                pass
        
        assets = assets_query.all()
        
        # إنشاء البيانات للتصدير
        export_data = []
        for asset in assets:
            export_data.append({
                'BranchCode': asset.floor.building.zone.branch.code,
                'Zone': asset.floor.building.zone.code,
                'Building Code': asset.floor.building.code,
                'Building Name': asset.floor.building.name,
                'Floor': asset.floor.code,
                'Type': asset.asset_type.code,
                'Code': asset.code.split('-')[-1],  # استخراج الجزء الأخير من الكود
                'Description': asset.description,
                'Full Code': asset.code,
                'Status': asset.status,
                'Created At': asset.created_at.strftime('%Y-%m-%d %H:%M:%S')
            })
        
        # إنشاء DataFrame
        df = pd.DataFrame(export_data)
        
        # إنشاء ملف Excel في الذاكرة
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Assets', index=False)
        
        output.seek(0)
        
        # تحديد اسم الملف
        filename = 'assets_export.xlsx'
        if building_code:
            filename = f'assets_{building_code}.xlsx'
        elif zone_code:
            filename = f'assets_{zone_code}.xlsx'
        elif branch_code:
            filename = f'assets_{branch_code}.xlsx'
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        flash(f'خطأ في تصدير البيانات: {str(e)}')
        return redirect(url_for('assets'))

@app.route('/import/assets', methods=['POST'])
@login_required
def import_assets():
    """استيراد الأصول من ملف Excel"""
    if not current_user.is_admin:
        flash('ليس لديك صلاحية لاستيراد البيانات')
        return redirect(url_for('assets'))
    
    try:
        if 'file' not in request.files:
            flash('لم يتم اختيار ملف')
            return redirect(url_for('assets'))
        
        file = request.files['file']
        if file.filename == '':
            flash('لم يتم اختيار ملف')
            return redirect(url_for('assets'))
        
        if not file.filename.lower().endswith(('.xlsx', '.xls')):
            flash('يجب أن يكون الملف من نوع Excel (.xlsx أو .xls)')
            return redirect(url_for('assets'))
        
        # قراءة ملف Excel
        df = pd.read_excel(file)
        
        # التحقق من وجود الأعمدة المطلوبة
        required_columns = ['BranchCode', 'Zone', 'Building Code', 'Building Name', 'Floor', 'Type', 'Code', 'Description']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            flash(f'الأعمدة التالية مفقودة في الملف: {", ".join(missing_columns)}')
            return redirect(url_for('assets'))
        
        imported_count = 0
        errors = []
        
        for index, row in df.iterrows():
            try:
                # التحقق من وجود الفرع أو إنشاؤه
                branch = Branch.query.filter_by(code=row['BranchCode']).first()
                if not branch:
                    branch = Branch(name=f"فرع {row['BranchCode']}", code=row['BranchCode'])
                    db.session.add(branch)
                    db.session.flush()
                
                # التحقق من وجود المنطقة أو إنشاؤها
                zone = Zone.query.filter_by(code=row['Zone'], branch_id=branch.id).first()
                if not zone:
                    zone = Zone(name=f"منطقة {row['Zone']}", code=row['Zone'], branch_id=branch.id)
                    db.session.add(zone)
                    db.session.flush()
                
                # التحقق من وجود المبنى أو إنشاؤه
                building = Building.query.filter_by(code=row['Building Code']).first()
                if not building:
                    building = Building(name=row['Building Name'], code=row['Building Code'], zone_id=zone.id)
                    db.session.add(building)
                    db.session.flush()
                
                # التحقق من وجود الطابق أو إنشاؤه
                floor = Floor.query.filter_by(code=row['Floor'], building_id=building.id).first()
                if not floor:
                    floor_names = {
                        'BLDG': 'مستوى المبنى',
                        'GF': 'الطابق الأرضي',
                        'F01': 'الطابق الأول',
                        'F02': 'الطابق الثاني',
                        'F03': 'الطابق الثالث',
                        'B01': 'الطابق السفلي الأول'
                    }
                    floor_name = floor_names.get(row['Floor'], f"طابق {row['Floor']}")
                    floor = Floor(name=floor_name, code=row['Floor'], building_id=building.id)
                    db.session.add(floor)
                    db.session.flush()
                
                # التحقق من وجود نوع الأصل أو إنشاؤه
                asset_type = AssetType.query.filter_by(code=row['Type']).first()
                if not asset_type:
                    type_descriptions = {
                        'ELV': 'مصاعد',
                        'PKG': 'مواقف سيارات',
                        'CLR': 'غرف تنظيف',
                        'COR': 'ممرات',
                        'WC': 'دورات مياه',
                        'CAF': 'كافيتيريا',
                        'IER': 'غرف كهرباء',
                        'PROJ': 'غرف عرض',
                        'OFC': 'مكاتب',
                        'IWH': 'مستودعات',
                        'ROM': 'غرف'
                    }
                    description = type_descriptions.get(row['Type'], row['Type'])
                    asset_type = AssetType(name=description, code=row['Type'], description=description)
                    db.session.add(asset_type)
                    db.session.flush()
                
                # إنشاء كود الأصل الكامل
                from utils import generate_asset_code, parse_asset_code
                
                # استخراج الرقم التسلسلي من الكود
                sequence_match = re.search(r'\d+$', str(row['Code']))
                sequence_number = int(sequence_match.group()) if sequence_match else 1
                
                # تحديد ما إذا كان الأصل يحتاج طابق أم لا
                assets_without_floor = ['ELV', 'PKG']
                floor_code = None if row['Type'] in assets_without_floor else row['Floor']
                
                full_code = generate_asset_code(
                    row['BranchCode'],
                    row['Zone'],
                    row['Building Code'],
                    floor_code,
                    row['Type'],
                    sequence_number
                )
                
                # التحقق من عدم وجود الأصل مسبقاً
                existing_asset = Asset.query.filter_by(code=full_code).first()
                if existing_asset:
                    continue  # تخطي الأصل إذا كان موجوداً
                
                # إنشاء الأصل الجديد
                asset = Asset(
                    code=full_code,
                    description=row['Description'],
                    asset_type_id=asset_type.id,
                    building_id=building.id,
                    floor_id=floor.id,
                    status='active',
                    created_at=datetime.now(),
                    updated_at=datetime.now()
                )
                
                db.session.add(asset)
                imported_count += 1
                
            except Exception as e:
                errors.append(f'خطأ في الصف {index + 2}: {str(e)}')
                continue
        
        # حفظ التغييرات
        db.session.commit()
        
        if imported_count > 0:
            flash(f'تم استيراد {imported_count} أصل بنجاح')
        
        if errors:
            flash(f'حدثت أخطاء في {len(errors)} صف. راجع البيانات وحاول مرة أخرى.')
        
        return redirect(url_for('assets'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'خطأ في استيراد البيانات: {str(e)}')
        return redirect(url_for('assets'))

# --- API إدارة المستخدمين ---
@app.route('/api/users', methods=['GET'])
@login_required
def get_users_api():
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    users = User.query.all()
    return jsonify({
        'success': True,
        'users': [{
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_admin': user.is_admin,
            'is_active': user.is_active,
            'role_id': user.role_id,
            'branch_id': user.branch_id,
            'created_at': user.created_at.isoformat() if user.created_at else None,
            'last_login': user.last_login.isoformat() if user.last_login else None
        } for user in users]
    })

@app.route('/api/users', methods=['POST'])
@login_required
def create_user():
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('username') or not data.get('email') or not data.get('password'):
            return jsonify({'success': False, 'message': 'جميع الحقول مطلوبة'})
        
        # التحقق من عدم وجود مستخدم بنفس الاسم أو البريد
        if User.query.filter_by(username=data['username']).first():
            return jsonify({'success': False, 'message': 'اسم المستخدم موجود بالفعل'})
        
        if User.query.filter_by(email=data['email']).first():
            return jsonify({'success': False, 'message': 'البريد الإلكتروني موجود بالفعل'})
        
        # إنشاء المستخدم الجديد
        user = User(
            username=data['username'],
            email=data['email'],
            is_admin=data.get('is_admin', False),
            is_active=data.get('is_active', True),
            role_id=data.get('role_id') if data.get('role_id') else None,
            branch_id=data.get('branch_id') if data.get('branch_id') else None
        )
        user.set_password(data['password'])
        
        db.session.add(user)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إنشاء المستخدم بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في إنشاء المستخدم: {str(e)}'})

@app.route('/api/users/<int:user_id>', methods=['GET'])
@login_required
def get_user(user_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    user = User.query.get_or_404(user_id)
    return jsonify({
        'success': True,
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'is_admin': user.is_admin,
        'is_active': user.is_active,
        'role_id': user.role_id,
        'branch_id': user.branch_id,
        'created_at': user.created_at.isoformat() if user.created_at else None,
        'last_login': user.last_login.isoformat() if user.last_login else None
    })

@app.route('/api/users/<int:user_id>', methods=['PUT'])
@login_required
def update_user(user_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        user = User.query.get_or_404(user_id)
        data = request.get_json()
        
        # التحقق من عدم وجود مستخدم آخر بنفس الاسم أو البريد
        if data.get('username') and data['username'] != user.username:
            if User.query.filter_by(username=data['username']).first():
                return jsonify({'success': False, 'message': 'اسم المستخدم موجود بالفعل'})
            user.username = data['username']
        
        if data.get('email') and data['email'] != user.email:
            if User.query.filter_by(email=data['email']).first():
                return jsonify({'success': False, 'message': 'البريد الإلكتروني موجود بالفعل'})
            user.email = data['email']
        
        # تحديث البيانات الأخرى
        if 'is_admin' in data:
            user.is_admin = data['is_admin']
        if 'is_active' in data:
            user.is_active = data['is_active']
        if 'role_id' in data:
            user.role_id = data['role_id'] if data['role_id'] else None
        if 'branch_id' in data:
            user.branch_id = data['branch_id'] if data['branch_id'] else None
        
        # تحديث كلمة المرور إذا تم توفيرها
        if data.get('password'):
            user.set_password(data['password'])
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث المستخدم بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في تحديث المستخدم: {str(e)}'})

@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@login_required
def delete_user(user_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        user = User.query.get_or_404(user_id)
        
        # منع حذف المستخدم الحالي
        if user.id == current_user.id:
            return jsonify({'success': False, 'message': 'لا يمكنك حذف حسابك الخاص'})
        
        db.session.delete(user)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف المستخدم بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في حذف المستخدم: {str(e)}'})

# --- API إدارة الأدوار ---
@app.route('/api/roles', methods=['GET'])
@login_required
def get_roles_api():
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    roles = Role.query.all()
    return jsonify({
        'success': True,
        'roles': [{
            'id': role.id,
            'name': role.name,
            'description': role.description,
            'permissions': role.permissions,
            'created_at': role.created_at.isoformat() if role.created_at else None
        } for role in roles]
    })

@app.route('/api/roles', methods=['POST'])
@login_required
def create_role():
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        data = request.get_json()
        
        # التحقق من البيانات المطلوبة
        if not data.get('name'):
            return jsonify({'success': False, 'message': 'اسم الدور مطلوب'})
        
        # التحقق من عدم وجود دور بنفس الاسم
        if Role.query.filter_by(name=data['name']).first():
            return jsonify({'success': False, 'message': 'اسم الدور موجود بالفعل'})
        
        # إنشاء الدور الجديد
        role = Role(
            name=data['name'],
            description=data.get('description', ''),
            permissions=data.get('permissions', '[]')
        )
        
        db.session.add(role)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم إنشاء الدور بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في إنشاء الدور: {str(e)}'})

@app.route('/api/roles/<int:role_id>', methods=['GET'])
@login_required
def get_role(role_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    role = Role.query.get_or_404(role_id)
    return jsonify({
        'success': True,
        'id': role.id,
        'name': role.name,
        'description': role.description,
        'permissions': role.permissions,
        'created_at': role.created_at.isoformat() if role.created_at else None
    })

@app.route('/api/roles/<int:role_id>', methods=['PUT'])
@login_required
def update_role(role_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        role = Role.query.get_or_404(role_id)
        data = request.get_json()
        
        # التحقق من عدم وجود دور آخر بنفس الاسم
        if data.get('name') and data['name'] != role.name:
            if Role.query.filter_by(name=data['name']).first():
                return jsonify({'success': False, 'message': 'اسم الدور موجود بالفعل'})
            role.name = data['name']
        
        # تحديث البيانات الأخرى
        if 'description' in data:
            role.description = data['description']
        if 'permissions' in data:
            role.permissions = data['permissions']
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم تحديث الدور بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في تحديث الدور: {str(e)}'})

@app.route('/api/roles/<int:role_id>', methods=['DELETE'])
@login_required
def delete_role(role_id):
    if not current_user.is_admin and not current_user.has_permission('manage_users'):
        return jsonify({'success': False, 'message': 'ليس لديك صلاحية للوصول'}), 403
    
    try:
        role = Role.query.get_or_404(role_id)
        
        # التحقق من عدم وجود مستخدمين مرتبطين بهذا الدور
        if User.query.filter_by(role_id=role.id).first():
            return jsonify({'success': False, 'message': 'لا يمكن حذف الدور لأنه مرتبط بمستخدمين'})
        
        db.session.delete(role)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'تم حذف الدور بنجاح'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'خطأ في حذف الدور: {str(e)}'})

# --- تشغيل التطبيق ---
if __name__ == '__main__':
    # إنشاء قاعدة البيانات إذا لم تكن موجودة
    with app.app_context():
        db.create_all()
        
        # إضافة مستخدم افتراضي إذا لم يكن هناك مستخدمين
        if User.query.count() == 0:
            admin = User(username='admin', email='admin@example.com', is_admin=True)
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
        
        # استيراد البيانات الأولية إذا كانت قاعدة البيانات فارغة
        if Branch.query.count() == 0:
            from import_data import import_initial_data
            import_initial_data()
    
    app.run(debug=True)