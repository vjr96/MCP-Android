"""
Session management for tracking executions and generating reports.
"""

import os
import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any


class ExecutionSession:
    """Manages a single execution session with logging and reporting."""
    
    def __init__(self, project_root: str = None):
        """Initialize a new execution session."""
        self.project_root = project_root or os.getcwd()
        self.timestamp = datetime.now()
        self.session_id = self.timestamp.strftime("%Y%m%d_%H%M%S")
        
        # Create session directory
        self.session_dir = Path(self.project_root) / "executions" / self.session_id
        self.screenshots_dir = self.session_dir / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize log
        self.actions: List[Dict[str, Any]] = []
        self.screenshot_count = 0
        
        # ✨ NEW: Metrics tracking
        self.metrics = {
            "total_tools_executed": 0,
            "tool_execution_times": {},  # tool_name -> [durations]
            "screenshots_taken": 0,
            "errors_encountered": 0,
            "xml_analyses": 0,
            "vision_analyses": 0,
            "smart_taps": 0,
            "successful_verifications": 0,
            "failed_verifications": 0,
            "popups_dismissed": 0,
            "scrolls_performed": 0
        }
        
        self._log_session_start()
    
    def _log_session_start(self):
        """Log the start of the session."""
        self.actions.append({
            "timestamp": self.timestamp.isoformat(),
            "action": "session_start",
            "session_id": self.session_id,
            "session_dir": str(self.session_dir)
        })
    
    def get_screenshot_path(self, name: str = None) -> str:
        """
        Get path for next screenshot.
        
        Args:
            name: Optional custom name for screenshot
            
        Returns:
            Absolute path for screenshot
        """
        self.screenshot_count += 1
        if name:
            filename = f"{self.screenshot_count:03d}_{name}.png"
        else:
            filename = f"{self.screenshot_count:03d}_screenshot.png"
        
        return str(self.screenshots_dir / filename)
    
    def log_action(self, tool_name: str, input_params: Dict[str, Any], 
                   result: str, duration: float = None):
        """
        Log a tool execution.
        
        Args:
            tool_name: Name of the tool executed
            input_params: Parameters passed to the tool
            result: Result returned by the tool
            duration: Execution time in seconds
        """
        action = {
            "timestamp": datetime.now().isoformat(),
            "action": "tool_execution",
            "tool": tool_name,
            "input": input_params,
            "result": result,
        }
        
        if duration is not None:
            action["duration_seconds"] = duration
        
        # ✨ NEW: Update metrics
        self.metrics["total_tools_executed"] += 1
        
        # Track execution times
        if duration is not None:
            if tool_name not in self.metrics["tool_execution_times"]:
                self.metrics["tool_execution_times"][tool_name] = []
            self.metrics["tool_execution_times"][tool_name].append(duration)
        
        # Track specific tool types
        if tool_name == "take_screenshot":
            self.metrics["screenshots_taken"] += 1
        elif tool_name == "analyze_screen":
            if input_params.get("use_vision"):
                self.metrics["vision_analyses"] += 1
            else:
                self.metrics["xml_analyses"] += 1
        elif tool_name == "smart_tap_element":
            self.metrics["smart_taps"] += 1
        elif tool_name == "verify_action":
            if "VERIFIED" in str(result):
                self.metrics["successful_verifications"] += 1
            else:
                self.metrics["failed_verifications"] += 1
        elif tool_name == "dismiss_popup":
            if "Dismissed" in str(result):
                self.metrics["popups_dismissed"] += 1
        elif tool_name == "scroll_until_found":
            self.metrics["scrolls_performed"] += 1
        
        # Track errors
        if "ERROR" in str(result) or "FAILED" in str(result):
            self.metrics["errors_encountered"] += 1
        
        self.actions.append(action)
    
    def log_message(self, role: str, content: str):
        """
        Log a chat message.
        
        Args:
            role: Message role (user/assistant)
            content: Message content
        """
        self.actions.append({
            "timestamp": datetime.now().isoformat(),
            "action": "message",
            "role": role,
            "content": content[:200]  # Truncate long messages
        })
    
    def generate_report(self) -> str:
        """
        Generate execution report.
        
        Returns:
            Path to generated report
        """
        report_path = self.session_dir / "report.md"
        
        # Count statistics
        tool_executions = [a for a in self.actions if a.get("action") == "tool_execution"]
        tools_used = {}
        for action in tool_executions:
            tool = action["tool"]
            tools_used[tool] = tools_used.get(tool, 0) + 1
        
        # Generate markdown report
        report = f"""# Execution Report
**Session ID:** {self.session_id}  
**Date:** {self.timestamp.strftime("%Y-%m-%d %H:%M:%S")}  
**Directory:** `{self.session_dir}`

---

## Summary

- **Total Actions:** {len(self.actions)}
- **Tools Executed:** {len(tool_executions)}
- **Screenshots Taken:** {self.screenshot_count}
- **Duration:** {(datetime.now() - self.timestamp).total_seconds():.1f}s

---

## Tools Used

"""
        
        for tool, count in sorted(tools_used.items(), key=lambda x: x[1], reverse=True):
            report += f"- **{tool}**: {count} times\n"
        
        report += "\n---\n\n## Detailed Timeline\n\n"
        
        for i, action in enumerate(self.actions, 1):
            timestamp = action["timestamp"].split("T")[1][:8]  # HH:MM:SS
            
            if action["action"] == "session_start":
                report += f"### {i}. Session Started\n"
                report += f"**Time:** {timestamp}  \n"
                report += f"**Session:** {action['session_id']}\n\n"
            
            elif action["action"] == "tool_execution":
                report += f"### {i}. Tool: `{action['tool']}`\n"
                report += f"**Time:** {timestamp}  \n"
                
                if action.get("input"):
                    report += f"**Input:**\n```json\n{json.dumps(action['input'], indent=2)}\n```\n"
                
                if action.get("result"):
                    result = action["result"][:500]  # Truncate long results
                    report += f"**Result:** {result}\n"
                
                if action.get("duration_seconds"):
                    report += f"**Duration:** {action['duration_seconds']:.2f}s\n"
                
                report += "\n"
            
            elif action["action"] == "message":
                role_icon = "👤" if action["role"] == "user" else "🤖"
                report += f"### {i}. {role_icon} {action['role'].title()} Message\n"
                report += f"**Time:** {timestamp}  \n"
                report += f"**Content:** {action['content']}\n\n"
        
        # Add screenshots section
        if self.screenshot_count > 0:
            report += "\n---\n\n## Screenshots\n\n"
            screenshots = sorted(self.screenshots_dir.glob("*.png"))
            for screenshot in screenshots:
                report += f"- [{screenshot.name}](./{screenshot.relative_to(self.session_dir)})\n"
        
        # ✨ NEW: Add metrics section
        report += "\n---\n\n## Performance Metrics\n\n"
        report += f"- **Total Tools Executed:** {self.metrics['total_tools_executed']}\n"
        report += f"- **Screenshots Taken:** {self.metrics['screenshots_taken']}\n"
        report += f"- **XML Analyses:** {self.metrics['xml_analyses']}\n"
        report += f"- **Vision Analyses:** {self.metrics['vision_analyses']}\n"
        report += f"- **Smart Taps:** {self.metrics['smart_taps']}\n"
        report += f"- **Successful Verifications:** {self.metrics['successful_verifications']}\n"
        report += f"- **Failed Verifications:** {self.metrics['failed_verifications']}\n"
        report += f"- **Popups Dismissed:** {self.metrics['popups_dismissed']}\n"
        report += f"- **Scrolls Performed:** {self.metrics['scrolls_performed']}\n"
        report += f"- **Errors Encountered:** {self.metrics['errors_encountered']}\n"
        
        # Token estimation
        xml_tokens = self.metrics['xml_analyses'] * 150
        vision_tokens = self.metrics['vision_analyses'] * 1500
        total_tokens = xml_tokens + vision_tokens
        cost_estimate = total_tokens * 0.000003  # Rough estimate
        
        report += f"\n### Token Usage (Estimated)\n"
        report += f"- **XML Tokens:** ~{xml_tokens:,}\n"
        report += f"- **Vision Tokens:** ~{vision_tokens:,}\n"
        report += f"- **Total Tokens:** ~{total_tokens:,}\n"
        report += f"- **Estimated Cost:** ${cost_estimate:.4f}\n"
        
        # Average execution times
        if self.metrics["tool_execution_times"]:
            report += f"\n### Average Tool Execution Times\n"
            for tool, times in sorted(self.metrics["tool_execution_times"].items()):
                avg_time = sum(times) / len(times)
                report += f"- **{tool}:** {avg_time:.2f}s (avg of {len(times)} executions)\n"
        
        # Write report
        report_path.write_text(report)
        
        # Also save JSON version with metrics
        json_path = self.session_dir / "report.json"
        json_path.write_text(json.dumps({
            "session_id": self.session_id,
            "timestamp": self.timestamp.isoformat(),
            "actions": self.actions,
            "metrics": self.metrics,
            "statistics": {
                "total_actions": len(self.actions),
                "tool_executions": len(tool_executions),
                "screenshots": self.screenshot_count,
                "tools_used": tools_used,
                "estimated_tokens": total_tokens,
                "estimated_cost": cost_estimate
            }
        }, indent=2))
        
        return str(report_path)
    
    def close(self):
        """Close the session and generate final report."""
        self.actions.append({
            "timestamp": datetime.now().isoformat(),
            "action": "session_end"
        })
        
        report_path = self.generate_report()
        print(f"\n📊 Session Report: {report_path}")
        print(f"📸 Screenshots: {self.screenshots_dir}")
