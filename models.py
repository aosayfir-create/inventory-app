# -*- coding: utf-8 -*-
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

# نموذج الأدوار
class Role(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)
    description = db.Column(db.String(255))
    permissions = db.Column(db.Text)  # JSON string of permissions
    users = db.relationship('User', backref='role', lazy=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Role {self.name}>'

# نموذج المستخدم
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    is_admin = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    role_id = db.Column(db.Integer, db.ForeignKey('role.id'), nullable=True)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=True)  # للمستخدمين المحدودين لفرع معين
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def has_permission(self, permission):
        """التحقق من وجود صلاحية معينة للمستخدم"""
        if self.is_admin:
            return True
        if not self.role or not self.role.permissions:
            return False
        try:
            import json
            permissions = json.loads(self.role.permissions)
            return permission in permissions
        except:
            return False
    
    def get_accessible_branches(self):
        """الحصول على الفروع التي يمكن للمستخدم الوصول إليها"""
        if self.is_admin:
            return Branch.query.all()
        elif self.branch_id:
            return [Branch.query.get(self.branch_id)]
        else:
            return []
    
    def __repr__(self):
        return f'<User {self.username}>'

# نموذج الفرع
class Branch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    zones = db.relationship('Zone', backref='branch', lazy=True)
    
    def __repr__(self):
        return f'<Branch {self.name}({self.code})>'

# نموذج المنطقة
class Zone(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    branch_id = db.Column(db.Integer, db.ForeignKey('branch.id'), nullable=False)
    buildings = db.relationship('Building', backref='zone', lazy=True)
    
    def __repr__(self):
        return f'<Zone {self.name}({self.code})>'

# نموذج المبنى
class Building(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    zone_id = db.Column(db.Integer, db.ForeignKey('zone.id'), nullable=False)
    floors = db.relationship('Floor', backref='building', lazy=True)
    
    def __repr__(self):
        return f'<Building {self.name}({self.code})>'

# نموذج الدور
class Floor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), nullable=False)  # BLDG, GF, F1, F2, RT, etc.
    building_id = db.Column(db.Integer, db.ForeignKey('building.id'), nullable=False)
    assets = db.relationship('Asset', backref='floor', lazy=True)
    
    def __repr__(self):
        return f'<Floor {self.name}({self.code})>'

# نموذج نوع الأصل الرئيسي
class AssetType(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    coding = db.Column(db.String(20), default='sequential')  # sequential
    numbering = db.Column(db.String(20), nullable=False)  # by_floor, by_building, global
    assets = db.relationship('Asset', backref='asset_type', lazy=True)
    
    def __repr__(self):
        return f'<AssetType {self.name}({self.code})>'

# نموذج نوع الأصل الفرعي
class SubAssetType(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    sub_assets = db.relationship('SubAsset', backref='sub_asset_type', lazy=True)
    
    def __repr__(self):
        return f'<SubAssetType {self.name}({self.code})>'

# نموذج الأصل الرئيسي
class Asset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)  # الكود الكامل: BR-ZN-BL-FL-TYPE##
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, inactive
    asset_type_id = db.Column(db.Integer, db.ForeignKey('asset_type.id'), nullable=False)
    floor_id = db.Column(db.Integer, db.ForeignKey('floor.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    sub_assets = db.relationship('SubAsset', backref='asset', lazy=True)
    
    # للغرف (ROM) فقط
    room_type = db.Column(db.String(10), nullable=True)  # CLR, OFC, LAB, etc.
    
    def __repr__(self):
        return f'<Asset {self.code}>'

# نموذج الأصل الفرعي
class SubAsset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)  # الكود الكامل: ASSET_CODE-SUBTYPE##
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, inactive
    asset_id = db.Column(db.Integer, db.ForeignKey('asset.id'), nullable=False)
    sub_asset_type_id = db.Column(db.Integer, db.ForeignKey('sub_asset_type.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<SubAsset {self.code}>'