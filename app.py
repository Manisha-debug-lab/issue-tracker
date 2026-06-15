import streamlit as st
import pandas as pd
from datetime import datetime
import sqlite3
import hashlib

DB_NAME = "issues.db"

# ====================== DATABASE SETUP ======================
def get_connection():
    return sqlite3.connect(DB_NAME, check_same_thread=False)


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def init_db():
    conn = get_connection()
    c = conn.cursor()

    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  username TEXT UNIQUE,
                  password TEXT,
                  role TEXT,
                  name TEXT)''')

    c.execute('''CREATE TABLE IF NOT EXISTS tickets
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  description TEXT,
                  status TEXT,
                  priority TEXT,
                  category TEXT,
                  created_by TEXT,
                  assigned_to TEXT,
                  created_at TEXT,
                  resolution TEXT)''')

    # Create default admin user if it doesn't exist yet
    c.execute("SELECT * FROM users WHERE username = ?", ("admin",))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username, password, role, name) VALUES (?, ?, ?, ?)",
            ("admin", hash_password("admin123"), "admin", "Admin User")
        )

    conn.commit()
    conn.close()


# ====================== AUTH HELPERS ======================
def verify_user(username, password):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT username, password, role, name FROM users WHERE username = ?", (username,))
    row = c.fetchone()
    conn.close()
    if row and row[1] == hash_password(password):
        return {"username": row[0], "role": row[2], "name": row[3]}
    return None


def create_user(username, password, role, name):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute(
            "INSERT INTO users (username, password, role, name) VALUES (?, ?, ?, ?)",
            (username, hash_password(password), role, name)
        )
        conn.commit()
        success = True
    except sqlite3.IntegrityError:
        success = False
    conn.close()
    return success


# ====================== LOGIN / REGISTER PAGE ======================
def login_page():
    st.title("🔐 Login - Enterprise Issue Tracker")

    tab1, tab2 = st.tabs(["Login", "Register"])

    with tab1:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login")
            if submitted:
                user = verify_user(username, password)
                if user:
                    st.session_state["user"] = user
                    st.rerun()
                else:
                    st.error("Invalid username or password")

        st.caption("Default admin login: **admin / admin123**")

    with tab2:
        with st.form("register_form"):
            new_username = st.text_input("Choose a username")
            new_name = st.text_input("Your full name")
            new_password = st.text_input("Choose a password", type="password")
            confirm_password = st.text_input("Confirm password", type="password")
            register_submitted = st.form_submit_button("Register")
            if register_submitted:
                if not new_username or not new_password:
                    st.error("Username and password are required")
                elif new_password != confirm_password:
                    st.error("Passwords do not match")
                else:
                    created = create_user(new_username, new_password, "agent", new_name or new_username)
                    if created:
                        st.success("Account created! Please log in using the Login tab.")
                    else:
                        st.error("That username is already taken")


# ====================== MAIN APP ======================
def main_app():
    user = st.session_state["user"]
    conn = get_connection()

    st.sidebar.markdown(f"**Logged in as:** {user['name']}")
    st.sidebar.markdown(f"**Role:** {user['role'].capitalize()}")
    if st.sidebar.button("Logout"):
        del st.session_state["user"]
        st.rerun()

    st.sidebar.divider()

    pages = ["Dashboard", "Log New Issue", "My Tickets", "All Tickets", "Resolutions"]
    page = st.sidebar.radio("Navigate", pages)

    st.title("🚀 Enterprise Issue Tracker")
    st.markdown("**Internal Ticketing & Resolution System**")

    if page == "Dashboard":
        st.header("Dashboard")
        df = pd.read_sql_query("SELECT * FROM tickets", conn)

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Tickets", len(df))
        col2.metric("Open", int((df["status"] == "Open").sum()) if not df.empty else 0)
        col3.metric("In Progress", int((df["status"] == "In Progress").sum()) if not df.empty else 0)
        col4.metric("Resolved", int((df["status"] == "Resolved").sum()) if not df.empty else 0)

        st.subheader("Recent Tickets")
        if not df.empty:
            st.dataframe(df.sort_values("created_at", ascending=False).head(10), use_container_width=True)
        else:
            st.info("No tickets yet. Use 'Log New Issue' to create one.")

    elif page == "Log New Issue":
        st.header("Log New Issue")
        with st.form("new_ticket"):
            title = st.text_input("Issue Title")
            description = st.text_area("Description")
            category = st.selectbox("Category", ["Hardware", "Software", "Network", "Access", "Other"])
            priority = st.selectbox("Priority", ["Low", "Medium", "High", "Critical"])

            submitted = st.form_submit_button("Submit Ticket")
            if submitted:
                if not title:
                    st.error("Please enter a title for the ticket.")
                else:
                    conn.execute(
                        """INSERT INTO tickets
                           (title, description, status, priority, category, created_by,
                            assigned_to, created_at, resolution)
                           VALUES (?, ?, 'Open', ?, ?, ?, '', ?, '')""",
                        (title, description, priority, category, user["username"],
                         datetime.now().strftime("%Y-%m-%d %H:%M"))
                    )
                    conn.commit()
                    st.success("Ticket logged successfully!")

    elif page == "My Tickets":
        st.header("My Tickets")
        df = pd.read_sql_query(
            "SELECT * FROM tickets WHERE created_by = ? ORDER BY created_at DESC",
            conn, params=(user["username"],)
        )
        if df.empty:
            st.info("You haven't logged any tickets yet.")
        else:
            status_filter = st.multiselect(
                "Filter by status",
                options=["Open", "In Progress", "Resolved", "Closed"],
                default=["Open", "In Progress", "Resolved", "Closed"]
            )
            filtered = df[df["status"].isin(status_filter)]
            st.dataframe(filtered, use_container_width=True)

    elif page == "All Tickets":
        st.header("All Tickets")

        df = pd.read_sql_query("SELECT * FROM tickets ORDER BY created_at DESC", conn)
        st.dataframe(df, use_container_width=True)

        if user["role"] == "admin":
            st.subheader("Update a Ticket")
            if df.empty:
                st.info("No tickets to update yet.")
            else:
                ticket_id = st.selectbox("Ticket ID", df["id"].tolist())
                new_status = st.selectbox("New Status", ["Open", "In Progress", "Resolved", "Closed"])
                assigned_to = st.text_input("Assign To (username)")
                resolution = st.text_area("Resolution Notes (if resolved)")

                if st.button("Update Ticket"):
                    conn.execute(
                        "UPDATE tickets SET status=?, assigned_to=?, resolution=? WHERE id=?",
                        (new_status, assigned_to, resolution, int(ticket_id))
                    )
                    conn.commit()
                    st.success(f"Ticket #{ticket_id} updated!")
                    st.rerun()
        else:
            st.info("Only admins can update ticket status or assignment.")

    elif page == "Resolutions":
        st.header("Resolved Tickets & Notes")
        df = pd.read_sql_query(
            "SELECT id, title, category, priority, assigned_to, resolution, created_at "
            "FROM tickets WHERE status IN ('Resolved', 'Closed') ORDER BY created_at DESC",
            conn
        )
        if df.empty:
            st.info("No resolved tickets yet.")
        else:
            st.dataframe(df, use_container_width=True)

    conn.close()


# ====================== ENTRY POINT ======================
st.set_page_config(page_title="Enterprise Issue Tracker", layout="wide")
init_db()

if "user" not in st.session_state:
    login_page()
else:
    main_app()
