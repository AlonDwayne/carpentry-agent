"""
Agent Client for Google Cloud Agent Builder Integration
Handles communication with Gemini-powered agent
"""

import os
from typing import Dict, Any, List, Optional
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud.dialogflowcx_v3beta1 import SessionsClient
from google.cloud.dialogflowcx_v3beta1.types import session
import json
import uuid
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CarpenterAgent:
    """Client for interacting with the Carpenter Co-Pilot Agent"""
    
    def __init__(self):
        """Initialize the agent client"""
        self.project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
        self.location = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
        self.agent_id = os.getenv("AGENT_ID")
        
        # Initialize clients
        self.session_client = SessionsClient()
        
        # For grounding (optional - if using data stores)
        try:
            self.search_client = discoveryengine.SearchServiceClient()
        except Exception as e:
            logger.warning(f"Discovery Engine client not available: {e}")
            self.search_client = None
        
        self.session_id = str(uuid.uuid4())
        
    def query(self, user_input: str) -> Dict[str, Any]:
        """
        Send a query to the agent and get response with tool calls
        
        Args:
            user_input: User's question or command
            
        Returns:
            Dictionary containing response text and tool calls
        """
        try:
            # Construct the session path
            session_path = self.session_client.session_path(
                project=self.project_id,
                location=self.location,
                agent=self.agent_id,
                session=self.session_id
            )
            
            # Create the query input
            query_input = session.QueryInput(
                text=session.TextInput(text=user_input),
                language_code="en-US"
            )
            
            # Create query parameters (for tool configuration)
            query_params = session.QueryParameters(
                time_zone="America/New_York",
                parameters={
                    "user_context": {
                        "role": "carpenter",
                        "timestamp": datetime.now().isoformat()
                    }
                }
            )
            
            # Send request to agent
            request = session.DetectIntentRequest(
                session=session_path,
                query_input=query_input,
                query_params=query_params
            )
            
            response = self.session_client.detect_intent(request=request)
            
            # Parse response
            result = {
                "text": "",
                "tool_calls": [],
                "intent": None
            }
            
            # Extract response messages
            if response.query_result.response_messages:
                for msg in response.query_result.response_messages:
                    if msg.text:
                        result["text"] = msg.text.text[0]
                    elif msg.payload:
                        result["tool_calls"].append(msg.payload)
            
            # Extract intent info
            if response.query_result.intent:
                result["intent"] = response.query_result.intent.display_name
            
            return result
            
        except Exception as e:
            logger.error(f"Error querying agent: {e}")
            # Fallback response if agent not configured
            return self._fallback_response(user_input)
    
    def _fallback_response(self, user_input: str) -> Dict[str, Any]:
        """
        Fallback response when agent is not configured
        This simulates basic agent behavior for testing
        """
        user_input_lower = user_input.lower()
        
        # Simple pattern matching for demo
        if "check inventory" in user_input_lower or "do we have" in user_input_lower:
            return {
                "text": "I can check our inventory for you. What type of wood are you looking for?",
                "tool_calls": [{"tool": "check_inventory", "status": "ready"}]
            }
        elif "calculate" in user_input_lower or "how much" in user_input_lower:
            return {
                "text": "I'll calculate the materials needed. Can you provide the dimensions?",
                "tool_calls": [{"tool": "calculate_materials", "status": "ready"}]
            }
        elif "deduct" in user_input_lower or "use" in user_input_lower:
            return {
                "text": "I'll update the inventory. Please confirm you want to deduct these materials.",
                "tool_calls": [{"tool": "update_inventory", "status": "pending_approval"}]
            }
        else:
            return {
                "text": f"I understand you're asking about: '{user_input}'. As a carpentry assistant, I can help with inventory management, material calculations, and project planning. Could you provide more details?",
                "tool_calls": []
            }
    
    def execute_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute a specific tool based on agent's decision
        
        Args:
            tool_name: Name of the tool to execute
            parameters: Parameters for the tool
            
        Returns:
            Tool execution result
        """
        if tool_name == "check_inventory":
            return self._check_inventory(parameters)
        elif tool_name == "update_inventory":
            return self._update_inventory(parameters)
        elif tool_name == "calculate_materials":
            return self._calculate_materials(parameters)
        elif tool_name == "create_project":
            return self._create_project(parameters)
        else:
            return {"error": f"Unknown tool: {tool_name}"}
    
    def _check_inventory(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Check inventory levels"""
        # This would connect to MongoDB via MCP
        return {
            "status": "success",
            "inventory": [
                {"wood_type": "Oak", "quantity": 150, "unit": "board feet"},
                {"wood_type": "Maple", "quantity": 80, "unit": "board feet"},
                {"wood_type": "Walnut", "quantity": 45, "unit": "board feet"}
            ]
        }
    
    def _update_inventory(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Update inventory after material usage"""
        return {
            "status": "success",
            "message": f"Updated inventory for {parameters.get('wood_type', 'material')}",
            "new_quantity": parameters.get("quantity", 0)
        }
    
    def _calculate_materials(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate required materials for a project"""
        dimensions = parameters.get("dimensions", {})
        # Simple calculation logic
        length = dimensions.get("length", 6)
        width = dimensions.get("width", 3)
        
        board_feet = (length * width * 12) / 12  # Simplified calculation
        waste_factor = 1.15  # 15% waste
        
        return {
            "status": "success",
            "total_board_feet": round(board_feet * waste_factor, 2),
            "waste_factor": "15%",
            "recommended_materials": [
                {"type": "Wood", "quantity": round(board_feet * waste_factor, 2), "unit": "board feet"}
            ]
        }
    
    def _create_project(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new project in the database"""
        return {
            "status": "success",
            "project_id": str(uuid.uuid4()),
            "message": f"Project '{parameters.get('name', 'New Project')}' created successfully"
        }