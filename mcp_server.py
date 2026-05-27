"""
MCP Server for MongoDB Integration
Exposes carpentry-specific tools for the agent
"""

import os
from typing import Dict, Any, List
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, OperationFailure
from datetime import datetime
import json
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize MongoDB
class MongoDBManager:
    def __init__(self):
        self.client = None
        self.db = None
        self.connect()
    
    def connect(self):
        """Establish MongoDB connection"""
        try:
            mongo_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
            database_name = os.getenv("MONGODB_DATABASE", "carpentry_shop")
            
            self.client = MongoClient(mongo_uri)
            self.db = self.client[database_name]
            
            # Test connection
            self.client.admin.command('ping')
            logger.info("✅ Connected to MongoDB")
            
            # Initialize collections
            self.ensure_collections()
            
        except ConnectionFailure as e:
            logger.error(f"❌ MongoDB connection failed: {e}")
            raise
    
    def ensure_collections(self):
        """Ensure required collections exist with proper indexes"""
        # Inventory collection
        if "inventory" not in self.db.list_collection_names():
            self.db.create_collection("inventory")
            logger.info("Created inventory collection")
        
        # Projects collection
        if "projects" not in self.db.list_collection_names():
            self.db.create_collection("projects")
            logger.info("Created projects collection")
        
        # Create indexes for better performance
        self.db.inventory.create_index("wood_type", unique=True)
        self.db.projects.create_index("name")
        self.db.projects.create_index("created_at")
    
    def get_inventory(self, wood_type: str = None) -> List[Dict]:
        """Get inventory items, optionally filtered by wood type"""
        query = {}
        if wood_type:
            query["wood_type"] = {"$regex": wood_type, "$options": "i"}
        
        cursor = self.db.inventory.find(query, {"_id": 0})
        return list(cursor)
    
    def update_inventory(self, wood_type: str, quantity_change: float, operation: str = "deduct") -> Dict:
        """
        Update inventory quantity
        
        Args:
            wood_type: Type of wood to update
            quantity_change: Amount to add or deduct
            operation: 'deduct' or 'add'
        """
        try:
            # Find current inventory
            item = self.db.inventory.find_one({"wood_type": wood_type})
            
            if not item:
                return {"error": f"Wood type '{wood_type}' not found in inventory"}
            
            # Calculate new quantity
            current_qty = item.get("quantity", 0)
            if operation == "deduct":
                if current_qty < quantity_change:
                    return {"error": f"Insufficient stock. Current: {current_qty}, Requested deduction: {quantity_change}"}
                new_quantity = current_qty - quantity_change
            else:  # add
                new_quantity = current_qty + quantity_change
            
            # Update database
            result = self.db.inventory.update_one(
                {"wood_type": wood_type},
                {
                    "$set": {
                        "quantity": new_quantity,
                        "last_updated": datetime.now().isoformat()
                    },
                    "$push": {
                        "history": {
                            "operation": operation,
                            "amount": quantity_change,
                            "timestamp": datetime.now().isoformat(),
                            "new_quantity": new_quantity
                        }
                    }
                }
            )
            
            if result.modified_count > 0:
                return {
                    "success": True,
                    "wood_type": wood_type,
                    "old_quantity": current_qty,
                    "new_quantity": new_quantity,
                    "operation": operation,
                    "amount_changed": quantity_change
                }
            else:
                return {"error": "Failed to update inventory"}
                
        except OperationFailure as e:
            logger.error(f"Database operation failed: {e}")
            return {"error": str(e)}
    
    def calculate_materials(self, dimensions: Dict) -> Dict:
        """
        Calculate required materials based on dimensions
        
        Args:
            dimensions: Dictionary with length, width, height in feet
        """
        length = dimensions.get("length", 0)
        width = dimensions.get("width", 0)
        height = dimensions.get("height", 0)
        
        # Calculate board feet (1 board foot = 1ft x 1ft x 1in)
        # Simplified formula: (length_ft * width_ft * thickness_in) / 12
        thickness_in = dimensions.get("thickness", 1)  # Default 1 inch
        
        board_feet = (length * width * thickness_in) / 12
        
        # Add waste factor based on complexity
        complexity = dimensions.get("complexity", "medium")
        waste_factors = {"simple": 1.1, "medium": 1.15, "complex": 1.25}
        waste_factor = waste_factors.get(complexity, 1.15)
        
        total_board_feet = board_feet * waste_factor
        
        # Calculate additional materials
        additional_materials = {
            "screws": (length * width * 4) / 2,  # Rough estimate
            "wood_glue": round(total_board_feet * 0.05, 2),  # 0.05 oz per board foot
            "sandpaper": "2 sheets"
        }
        
        return {
            "net_board_feet": round(board_feet, 2),
            "waste_factor": f"{int((waste_factor - 1) * 100)}%",
            "total_board_feet": round(total_board_feet, 2),
            "additional_materials": additional_materials,
            "recommended_wood_types": ["Oak", "Maple", "Walnut"]  # Based on project type
        }
    
    def get_low_stock_alerts(self, threshold: int = 50) -> List[Dict]:
        """Get items with quantity below threshold"""
        cursor = self.db.inventory.find(
            {"quantity": {"$lt": threshold}},
            {"_id": 0}
        )
        return list(cursor)
    
    def create_project(self, project_data: Dict) -> Dict:
        """Create a new project in the database"""
        project_data["created_at"] = datetime.now().isoformat()
        project_data["status"] = project_data.get("status", "Planning")
        
        result = self.db.projects.insert_one(project_data)
        
        return {
            "success": True,
            "project_id": str(result.inserted_id),
            "message": f"Project '{project_data.get('name', 'Unnamed')}' created"
        }

# FastAPI app for MCP server
app = FastAPI(title="Carpentry MCP Server", version="1.0.0")
db_manager = MongoDBManager()

# Pydantic models for request validation
class InventoryUpdate(BaseModel):
    wood_type: str
    quantity_change: float
    operation: str = "deduct"

class MaterialCalculation(BaseModel):
    length: float
    width: float
    thickness: float = 1.0
    complexity: str = "medium"

class ProjectCreate(BaseModel):
    name: str
    project_type: str
    client: str = "Walk-in"
    dimensions: str = ""
    notes: str = ""
    due_date: str = ""

@app.get("/tools")
async def list_tools():
    """List available MCP tools"""
    return {
        "tools": [
            {
                "name": "get_inventory",
                "description": "Get current inventory levels",
                "parameters": {"wood_type": "string (optional)"}
            },
            {
                "name": "update_inventory",
                "description": "Add or deduct materials from inventory",
                "parameters": {"wood_type": "string", "quantity_change": "float", "operation": "string"}
            },
            {
                "name": "calculate_materials",
                "description": "Calculate required materials for a project",
                "parameters": {"dimensions": "object"}
            },
            {
                "name": "get_low_stock_alerts",
                "description": "Get items with low stock levels",
                "parameters": {"threshold": "integer (default: 50)"}
            },
            {
                "name": "create_project",
                "description": "Create a new project in the database",
                "parameters": {"project_data": "object"}
            }
        ]
    }

@app.post("/tools/get_inventory")
async def handle_get_inventory(wood_type: str = None):
    """Handle get_inventory tool call"""
    try:
        result = db_manager.get_inventory(wood_type)
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tools/update_inventory")
async def handle_update_inventory(update: InventoryUpdate):
    """Handle update_inventory tool call"""
    try:
        result = db_manager.update_inventory(
            update.wood_type,
            update.quantity_change,
            update.operation
        )
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tools/calculate_materials")
async def handle_calculate_materials(dimensions: MaterialCalculation):
    """Handle calculate_materials tool call"""
    try:
        result = db_manager.calculate_materials(dimensions.dict())
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/tools/low_stock")
async def handle_low_stock(threshold: int = 50):
    """Handle get_low_stock_alerts tool call"""
    try:
        result = db_manager.get_low_stock_alerts(threshold)
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/tools/create_project")
async def handle_create_project(project: ProjectCreate):
    """Handle create_project tool call"""
    try:
        result = db_manager.create_project(project.dict())
        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)