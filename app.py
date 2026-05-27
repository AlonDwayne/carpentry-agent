"""
Carpenter's Co-Pilot - Main Application
An AI agent that manages carpentry inventory, calculates materials,
and automates project workflows.
"""

import streamlit as st
import asyncio
import pandas as pd
from datetime import datetime
from typing import Dict, Any, List
import plotly.express as px
from agent_client import CarpenterAgent
from pymongo import MongoClient
import os
from dotenv import load_dotenv
import json

# Load environment variables
load_dotenv()

# Page configuration
st.set_page_config(
    page_title="Carpenter's Co-Pilot",
    page_icon="🪚",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for better UI
st.markdown("""
<style>
    .stApp {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    }
    .main-header {
        background: rgba(255,255,255,0.95);
        padding: 2rem;
        border-radius: 10px;
        margin-bottom: 2rem;
    }
    .metric-card {
        background: white;
        padding: 1rem;
        border-radius: 10px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }
    .inventory-status {
        padding: 0.5rem;
        border-radius: 5px;
        margin: 0.25rem 0;
    }
    .low-stock {
        background-color: #ffebee;
        border-left: 4px solid #f44336;
    }
    .good-stock {
        background-color: #e8f5e9;
        border-left: 4px solid #4caf50;
    }
</style>
""", unsafe_allow_html=True)

# Initialize MongoDB connection
@st.cache_resource
def init_mongodb():
    """Initialize MongoDB connection"""
    client = MongoClient(os.getenv("MONGODB_URI", "mongodb://localhost:27017"))
    db = client[os.getenv("MONGODB_DATABASE", "carpentry_shop")]
    return db

# Initialize Agent
@st.cache_resource
def init_agent():
    """Initialize the Carpenter Agent"""
    return CarpenterAgent()

# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "current_project" not in st.session_state:
    st.session_state.current_project = None
if "agent" not in st.session_state:
    st.session_state.agent = init_agent()
if "db" not in st.session_state:
    st.session_state.db = init_mongodb()

def get_inventory_summary():
    """Get inventory summary from MongoDB"""
    try:
        inventory_collection = st.session_state.db.inventory
        inventory = list(inventory_collection.find({}, {"_id": 0}))
        return inventory
    except Exception as e:
        st.error(f"Error fetching inventory: {e}")
        return []

def display_inventory_dashboard():
    """Display inventory dashboard with metrics"""
    inventory = get_inventory_summary()
    
    if not inventory:
        st.info("No inventory data found. Start by adding some materials!")
        return
    
    # Create DataFrame
    df = pd.DataFrame(inventory)
    
    # Metrics row
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        total_items = len(df)
        st.metric("Total Materials", total_items)
    
    with col2:
        total_board_feet = df['board_feet'].sum() if 'board_feet' in df.columns else 0
        st.metric("Total Board Feet", f"{total_board_feet:,.0f}")
    
    with col3:
        total_value = df['cost'].sum() if 'cost' in df.columns else 0
        st.metric("Inventory Value", f"${total_value:,.2f}")
    
    with col4:
        low_stock = len(df[df['quantity'] < df.get('min_quantity', 5)])
        st.metric("Low Stock Items", low_stock, delta="-alert" if low_stock > 0 else "")
    
    # Inventory chart
    if 'wood_type' in df.columns and 'board_feet' in df.columns:
        fig = px.bar(
            df, 
            x='wood_type', 
            y='board_feet',
            title="Board Feet by Wood Type",
            color='wood_type',
            color_discrete_sequence=px.colors.qualitative.Set3
        )
        st.plotly_chart(fig, use_container_width=True)
    
    # Detailed inventory table
    with st.expander("📋 Detailed Inventory"):
        st.dataframe(df, use_container_width=True)

def create_new_project_form():
    """Form to create a new carpentry project"""
    with st.form("new_project_form"):
        st.subheader("🆕 Create New Project")
        
        col1, col2 = st.columns(2)
        
        with col1:
            project_name = st.text_input("Project Name")
            project_type = st.selectbox(
                "Project Type",
                ["Table", "Chair", "Cabinet", "Shelving", "Other"]
            )
        
        with col2:
            client_name = st.text_input("Client Name (Optional)")
            due_date = st.date_input("Due Date")
        
        dimensions = st.text_area(
            "Dimensions (e.g., '6ft x 3ft x 30in')",
            placeholder="Enter project dimensions..."
        )
        
        notes = st.text_area("Additional Notes")
        
        submitted = st.form_submit_button("Create Project")
        
        if submitted and project_name:
            project_data = {
                "name": project_name,
                "type": project_type,
                "client": client_name or "Walk-in",
                "due_date": due_date.isoformat(),
                "dimensions": dimensions,
                "notes": notes,
                "status": "Planning",
                "created_at": datetime.now().isoformat(),
                "materials_allocated": [],
                "total_cost": 0
            }
            
            try:
                # Insert into MongoDB
                projects_collection = st.session_state.db.projects
                result = projects_collection.insert_one(project_data)
                st.session_state.current_project = str(result.inserted_id)
                st.success(f"✅ Project '{project_name}' created successfully!")
                st.rerun()
            except Exception as e:
                st.error(f"Error creating project: {e}")

def chat_interface():
    """Main chat interface with the agent"""
    st.markdown("### 💬 Chat with Your Agent")
    
    # Display chat history
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if "data" in message:
                with st.expander("📊 View Details"):
                    st.json(message["data"])
    
    # Chat input
    if prompt := st.chat_input("What would you like to build today?"):
        # Add user message
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        
        # Get agent response
        with st.chat_message("assistant"):
            with st.spinner("🤔 Agent is thinking..."):
                try:
                    # Query the agent
                    response = st.session_state.agent.query(prompt)
                    
                    # Display response
                    st.markdown(response["text"])
                    
                    # Show tool calls if any
                    if response.get("tool_calls"):
                        with st.expander("🔧 Tools Used"):
                            for tool_call in response["tool_calls"]:
                                st.code(json.dumps(tool_call, indent=2))
                    
                    # Add to history
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": response["text"],
                        "data": response.get("tool_calls")
                    })
                    
                except Exception as e:
                    st.error(f"Error communicating with agent: {e}")

def main():
    """Main application"""
    
    # Header
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("""
        <div class="main-header" style="text-align: center;">
            <h1>🪚 Carpenter's Co-Pilot</h1>
            <p>AI-Powered Inventory Management & Project Planning</p>
        </div>
        """, unsafe_allow_html=True)
    
    # Sidebar
    with st.sidebar:
        st.markdown("## 🧭 Navigation")
        page = st.radio(
            "Select Page",
            ["💬 Chat Assistant", "📦 Inventory Dashboard", "🆕 New Project", "📋 Project History"]
        )
        
        st.markdown("---")
        st.markdown("### 🪵 Quick Actions")
        
        if st.button("📊 Check Low Stock"):
            inventory = get_inventory_summary()
            low_stock = [item for item in inventory if item.get('quantity', 0) < item.get('min_quantity', 5)]
            if low_stock:
                st.warning(f"⚠️ {len(low_stock)} items need reordering")
                for item in low_stock:
                    st.write(f"- {item['wood_type']}: {item['quantity']} units")
            else:
                st.success("✅ All inventory levels are good!")
        
        if st.button("📈 Generate Report"):
            st.info("Feature coming soon!")
        
        st.markdown("---")
        st.markdown("### ℹ️ About")
        st.info("""
        This AI agent helps carpenters:
        - Manage inventory in real-time
        - Calculate material requirements
        - Create and track projects
        - Automate quoting and ordering
        """)
    
    # Main content
    if page == "💬 Chat Assistant":
        chat_interface()
        
        # Example prompts
        with st.expander("💡 Example Prompts"):
            st.markdown("""
            - "I need to build a 6-foot farmhouse table. What materials do I need?"
            - "Check if we have enough walnut for a dining table project"
            - "Deduct 15 board feet of maple from inventory for the kitchen cabinet project"
            - "What's the total value of our oak inventory?"
            - "Create a cut list for a coffee table (4ft x 2ft x 18in) using cherry wood"
            """)
    
    elif page == "📦 Inventory Dashboard":
        st.markdown("## 📦 Inventory Management Dashboard")
        display_inventory_dashboard()
        
        # Add inventory form
        with st.expander("➕ Add New Inventory Item"):
            with st.form("add_inventory"):
                col1, col2 = st.columns(2)
                with col1:
                    wood_type = st.text_input("Wood Type")
                    quantity = st.number_input("Quantity (board feet)", min_value=0.0)
                with col2:
                    thickness = st.selectbox("Thickness", ["4/4", "5/4", "6/4", "8/4", "12/4"])
                    cost_per_bf = st.number_input("Cost per Board Foot ($)", min_value=0.0)
                
                min_quantity = st.number_input("Minimum Stock Alert Level", value=50)
                
                submitted = st.form_submit_button("Add to Inventory")
                
                if submitted and wood_type:
                    try:
                        inventory_collection = st.session_state.db.inventory
                        inventory_collection.insert_one({
                            "wood_type": wood_type,
                            "quantity": quantity,
                            "thickness": thickness,
                            "cost_per_bf": cost_per_bf,
                            "cost": quantity * cost_per_bf,
                            "min_quantity": min_quantity,
                            "last_updated": datetime.now().isoformat()
                        })
                        st.success(f"✅ Added {quantity} board feet of {wood_type}")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Error adding inventory: {e}")
    
    elif page == "🆕 New Project":
        create_new_project_form()
    
    elif page == "📋 Project History":
        st.markdown("## 📋 Project History")
        
        try:
            projects_collection = st.session_state.db.projects
            projects = list(projects_collection.find({}, {"_id": 0}).sort("created_at", -1))
            
            if projects:
                for project in projects:
                    with st.container():
                        col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
                        with col1:
                            st.markdown(f"**{project['name']}**")
                            st.caption(f"Type: {project['type']}")
                        with col2:
                            st.markdown(f"**Status:** {project.get('status', 'Planning')}")
                        with col3:
                            st.markdown(f"**Due:** {project.get('due_date', 'N/A')}")
                        with col4:
                            if st.button("View", key=f"view_{project['name']}"):
                                st.json(project)
                        st.divider()
            else:
                st.info("No projects found. Create your first project!")
        except Exception as e:
            st.error(f"Error fetching projects: {e}")

if __name__ == "__main__":
    main()