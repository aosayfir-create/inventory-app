# -*- coding: utf-8 -*-
from flask import Flask, render_template, request
import sqlite3
import os

app = Flask(__name__)

# مسار قاعدة البيانات المشتركة
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'instance', 'inventory.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def index():
    search_query = request.args.get('search', '')
    conn = get_db_connection()

    if search_query:
        query = '''
            SELECT a.code, a.description, a.status, at.name as type_name, f.name as floor_name, b.name as building_name
            FROM asset a
            JOIN asset_type at ON a.asset_type_id = at.id
            JOIN floor f ON a.floor_id = f.id
            JOIN building b ON f.building_id = b.id
            WHERE a.code LIKE ? OR a.description LIKE ?
        '''
        assets = conn.execute(query, ('%' + search_query + '%', '%' + search_query + '%')).fetchall()
    else:
        query = '''
            SELECT a.code, a.description, a.status, at.name as type_name, f.name as floor_name, b.name as building_name
            FROM asset a
            JOIN asset_type at ON a.asset_type_id = at.id
            JOIN floor f ON a.floor_id = f.id
            JOIN building b ON f.building_id = b.id
            LIMIT 100
        '''
        assets = conn.execute(query).fetchall()

    conn.close()
    return render_template('index.html', assets=assets, search_query=search_query)

if __name__ == '__main__':
    app.run(port=5001, debug=True)
