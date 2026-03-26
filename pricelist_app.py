import streamlit as st
import pandas as pd
from fpdf import FPDF
import sqlite3
import re
import time

DB_NAME = "pricelist_inventory.db"

# --- Database Core ---
def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS product_categories (name TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE IF NOT EXISTS item_mapping (child_name TEXT PRIMARY KEY, parent_category TEXT)")
        conn.execute("""CREATE TABLE IF NOT EXISTS users 
                     (username TEXT PRIMARY KEY, password TEXT, role TEXT, 
                      category_access TEXT, item_access TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                     timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, user TEXT, item TEXT, qty REAL, total REAL)""")
        conn.execute("INSERT OR IGNORE INTO users VALUES ('admin', 'admin123', 'Admin', 'All', 'All')")
        conn.execute("INSERT OR IGNORE INTO users VALUES ('sale1', 'sale123', 'Salesman', 'Structure', 'U Beam')")
        
        count = conn.execute("SELECT COUNT(*) FROM product_categories").fetchone()[0]
        if count == 0:
            defaults = ["Cement", "Structure", "Deformed Bar", "Plywood", "PPGI/GI", "Others"]
            conn.executemany("INSERT INTO product_categories VALUES (?)", [(d,) for d in defaults])

def get_all_categories():
    with sqlite3.connect(DB_NAME) as conn:
        res = conn.execute("SELECT name FROM product_categories").fetchall()
    return [r[0] for r in res]

def get_sub_tables(cat_name):
    with sqlite3.connect(DB_NAME) as conn:
        res = conn.execute("SELECT child_name FROM item_mapping WHERE parent_category = ?", (cat_name,)).fetchall()
    return [r[0] for r in res]

def save_table_data(df, table_name):
    clean_name = re.sub(r'\W+', '', table_name)
    if not clean_name: return
    with sqlite3.connect(DB_NAME) as conn:
        df.to_sql(clean_name, conn, if_exists="replace", index=False)

def generate_pdf(df, title):
    pdf = FPDF(orientation='L', unit='mm', format='A4')
    pdf.add_page()
    pdf.set_font("Helvetica", 'B', 16)
    pdf.cell(0, 10, txt=f"Price List - {title}", ln=True, align='C')
    pdf.ln(10)
    cols = df.columns.tolist()
    col_width = 280 / (len(cols) if cols else 1)
    pdf.set_font("Helvetica", 'B', 10)
    for c in cols: pdf.cell(col_width, 10, str(c), 1, 0, 'C')
    pdf.ln()
    pdf.set_font("Helvetica", size=9)
    for _, row in df.iterrows():
        for c in cols: pdf.cell(col_width, 10, str(row[c]).encode('latin-1', 'replace').decode('latin-1'), 1)
        pdf.ln()
    return bytes(pdf.output())

# --- UI PAGES ---

def show_category_mgmt():
    st.title("📂 Product Category Management")
    all_cats = get_all_categories()
    c1, c2 = st.columns(2)
    with c1:
        with st.form("add_cat"):
            new_c = st.text_input("New Category Name")
            if st.form_submit_button("Add"):
                with sqlite3.connect(DB_NAME) as conn:
                    conn.execute("INSERT OR IGNORE INTO product_categories VALUES (?)", (new_c,))
                st.rerun()
    with c2:
        to_del = st.selectbox("Select Category to Remove", ["---"] + all_cats)
        if st.button("Delete Category", type="primary"):
            with sqlite3.connect(DB_NAME) as conn:
                conn.execute("DELETE FROM product_categories WHERE name = ?", (to_del,))
            st.rerun()

def show_admin_dashboard():
    st.title("📊 Strategic Product Dashboard")
    all_cats = get_all_categories()
    with sqlite3.connect(DB_NAME) as conn:
        total_products = conn.execute("SELECT COUNT(*) FROM item_mapping").fetchone()[0]
    
    m1, m2 = st.columns(2)
    m1.metric("Total Categories", len(all_cats))
    m2.metric("Total Product Tables", total_products)

    st.divider()
    sel_cat = st.selectbox("Select Category", all_cats, key="dash_cat")
    tables = get_sub_tables(sel_cat)
    if tables:
        target_prod = st.selectbox("Select Product to View", tables, key="dash_prod")
        clean_name = re.sub(r'\W+', '', target_prod)
        with sqlite3.connect(DB_NAME) as conn:
            df = pd.read_sql_query(f"SELECT * FROM {clean_name}", conn).astype(str)
        st.info(f"Total Items in {target_prod}: {len(df)}")
        st.dataframe(df, use_container_width=True, hide_index=True)

def show_price_editor():
    st.title("🛠️ Price & Table Editor")
    all_cats = get_all_categories()
    allowed = all_cats if st.session_state.access_cat == "All" else [st.session_state.access_cat]
    sel_cat = st.selectbox("Select Category", allowed)

    with st.expander("➕ Design New Product Table"):
        new_product_name = st.text_input("Table/Product Name")
        if "design_cols" not in st.session_state: st.session_state.design_cols = ["Item", "Size", "Price"]
        for idx, col in enumerate(st.session_state.design_cols):
            st.session_state.design_cols[idx] = st.text_input(f"Column {idx+1}", value=col, key=f"design_{idx}")
        
        c1, c2 = st.columns(2)
        if c1.button("➕ Add Col"): st.session_state.design_cols.append(f"Col_{len(st.session_state.design_cols)+1}"); st.rerun()
        if c2.button("➖ Rem Col") and len(st.session_state.design_cols) > 1: st.session_state.design_cols.pop(); st.rerun()

        if st.button("🚀 Create Table"):
            if new_product_name.strip():
                save_table_data(pd.DataFrame(columns=st.session_state.design_cols), new_product_name)
                with sqlite3.connect(DB_NAME) as conn:
                    conn.execute("INSERT OR REPLACE INTO item_mapping VALUES (?, ?)", (new_product_name, sel_cat))
                st.success("Table Created!"); time.sleep(1); st.rerun()

    st.divider()
    tables = get_sub_tables(sel_cat)
    if tables:
        target = st.selectbox("Select Table to Edit", tables)
        clean = re.sub(r'\W+', '', target)
        with sqlite3.connect(DB_NAME) as conn:
            df = pd.read_sql_query(f"SELECT * FROM {clean}", conn).astype(str)
        edited = st.data_editor(df, num_rows="dynamic", use_container_width=True, key=f"ed_{target}")
        if st.button("💾 Save Data"): save_table_data(edited, target); st.toast("Saved!")

def show_sales_terminal():
    st.title("📊 Sales Terminal")
    cat = st.session_state.access_cat
    if cat == "All": cat = st.selectbox("Category", get_all_categories())
    tables = get_sub_tables(cat)
    if tables:
        target = st.selectbox("Select Product", tables)
        clean = re.sub(r'\W+', '', target)
        with sqlite3.connect(DB_NAME) as conn:
            df = pd.read_sql_query(f"SELECT * FROM {clean}", conn).astype(str)
        st.dataframe(df, use_container_width=True)

        if not df.empty and "Price" in df.columns:
            st.divider()
            st.subheader("🔢 Calculator")
            temp_df = df.copy()
            filter_cols = [c for c in df.columns if c != 'Price']
            selected_values = {}
            cols_layout = st.columns(len(filter_cols) if len(filter_cols) < 4 else 3)
            
            for idx, col_name in enumerate(filter_cols):
                with cols_layout[idx % len(cols_layout)]:
                    val = st.selectbox(f"Select {col_name}", temp_df[col_name].unique(), key=f"f_{col_name}")
                    temp_df = temp_df[temp_df[col_name] == val]
                    selected_values[col_name] = val

            if len(temp_df) > 0:
                try:
                    price = float(re.sub(r'[^\d.]', '', str(temp_df['Price'].values[0])))
                    qty = st.number_input("Qty", min_value=1.0)
                    st.metric("Total", f"{price * qty:,.0f} MMK")
                    if st.button("📝 Log Sale"):
                        summary = " | ".join([str(v) for v in selected_values.values()])
                        with sqlite3.connect(DB_NAME) as conn:
                            conn.execute("INSERT INTO transactions (user, item, qty, total) VALUES (?,?,?,?)",
                                         (st.session_state.username, summary, qty, price*qty))
                        st.success("Sale Recorded!")
                except: st.error("Price format error")

def show_user_management():
    st.title("👥 User & Permission Control")
    t1, t2 = st.tabs(["User List", "Create New User"])
    
    with t1:
        with sqlite3.connect(DB_NAME) as conn:
            user_df = pd.read_sql_query("SELECT username, role, category_access, item_access FROM users", conn)
            st.dataframe(user_df, use_container_width=True)
            
    with t2:
        with st.form("new_user_form"):
            st.subheader("Add New User")
            u = st.text_input("Username")
            p = st.text_input("Password", type="password")
            r = st.selectbox("Role", ["Salesman", "Product Manager", "Admin"])
            
            # ၁။ Category ကို အရင်ရွေးခိုင်းမယ်
            all_cats = get_all_categories()
            c_acc = st.selectbox("Assign Category Access", ["All"] + all_cats)
            
            # ၂။ Category အပေါ်မူတည်ပြီး Table စာရင်းကို ဆွဲထုတ်မယ်
            # Form ထဲမှာဖြစ်လို့ c_acc ပြောင်းတာနဲ့ table list ချက်ချင်း update ဖြစ်ချင်ရင်
            # 'available_tables' ကို database ကနေ တိုက်ရိုက်ခေါ်ရပါမယ်
            
            if c_acc == "All":
                available_tables = ["All"]
            else:
                # ဤနေရာတွင် database ဆီကနေ category နဲ့ဆိုင်တဲ့ table list ကို လှမ်းယူပါမယ်
                available_tables = ["All"] + get_sub_tables(c_acc)
            
            # ၃။ ရလာတဲ့ table list ကိုမှ selectbox ထဲပြန်ထည့်မယ်
            i_acc = st.selectbox("Assign Specific Product/Table Access", available_tables)
            
            if st.form_submit_button("Create User"):
                if u.strip() and p.strip():
                    try:
                        with sqlite3.connect(DB_NAME) as conn:
                            conn.execute("INSERT INTO users VALUES (?,?,?,?,?)", 
                                         (u, p, r, c_acc, i_acc))
                        st.success(f"User '{u}' created successfully!")
                        time.sleep(1)
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("Username ရှိပြီးသားဖြစ်နေပါသည်။")
                else:
                    st.error("Username နှင့် Password ရိုက်ထည့်ပါ။")

# --- MAIN LOGIC ---
init_db()
if "logged_in" not in st.session_state:
    st.session_state.update({"logged_in": False, "role": None, "username": None, "access_cat": "All", "active_page": "Home"})

if not st.session_state.logged_in:
    st.title("🔐 Login")
    with st.form("login"):
        u, p = st.text_input("User"), st.text_input("Pass", type="password")
        if st.form_submit_button("Login"):
            with sqlite3.connect(DB_NAME) as conn:
                res = conn.execute("SELECT role, category_access FROM users WHERE username=? AND password=?", (u,p)).fetchone()
            if res:
                st.session_state.update({"logged_in": True, "role": res[0], "access_cat": res[1], "username": u})
                st.rerun()
            else: st.error("Denied")
    st.stop()

# --- ROUTER & SIDEBAR ---
role = st.session_state.role
st.sidebar.title(f"👤 {st.session_state.username}")
if st.sidebar.button("Log Out"): st.session_state.logged_in = False; st.rerun()
st.sidebar.divider()

if role == "Admin":
    if st.sidebar.button("🏠 Dashboard"): st.session_state.active_page = "Home"
    if st.sidebar.button("📂 Categories"): st.session_state.active_page = "Categories"
    if st.sidebar.button("🛠️ Editor"): st.session_state.active_page = "Editor"
    if st.sidebar.button("📊 Sales"): st.session_state.active_page = "Sales"
    if st.sidebar.button("👥 Users"): st.session_state.active_page = "Users"
elif role == "Product Manager":
    if st.sidebar.button("🏠 Dashboard"): st.session_state.active_page = "Home"
    if st.sidebar.button("🛠️ Editor"): st.session_state.active_page = "Editor"
else:
    st.session_state.active_page = "Sales"

# Page Routing
pg = st.session_state.active_page
if pg == "Home": show_admin_dashboard()
elif pg == "Categories": show_category_mgmt()
elif pg == "Editor": show_price_editor()
elif pg == "Sales": show_sales_terminal()
elif pg == "Users": show_user_management()