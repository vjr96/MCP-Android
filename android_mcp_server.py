"""
Complete Android MCP Server with all optimizations
"""
from mcp.server.fastmcp import FastMCP
from pydantic import Field
from android.adb_manager import ADBManager
from typing import Optional
import xml.etree.ElementTree as ET
import re
import time

mcp = FastMCP("Android MCP")

# === SINGLETON ADB INSTANCE ===
_adb_instance: Optional[ADBManager] = None

def get_adb() -> ADBManager:
    """Get singleton ADB manager instance - preserves adaptive timeouts and state."""
    global _adb_instance
    if _adb_instance is None:
        _adb_instance = ADBManager()
    return _adb_instance

# === HELPER FUNCTIONS ===

def parse_element_bounds(bounds_str: str) -> tuple:
    """Parse bounds string like '[x1,y1][x2,y2]' into center coordinates and dimensions."""
    try:
        matches = re.findall(r'\[(\d+),(\d+)\]', bounds_str)
        if len(matches) == 2:
            x1, y1 = int(matches[0][0]), int(matches[0][1])
            x2, y2 = int(matches[1][0]), int(matches[1][1])
            center_x = (x1 + x2) // 2
            center_y = (y1 + y2) // 2
            width = x2 - x1
            height = y2 - y1
            return (center_x, center_y, width, height)
    except:
        pass
    return None


def build_parent_map(root) -> dict:
    """Build a map from child elements to their parents for ancestor traversal."""
    parent_map = {}
    for parent in root.iter():
        for child in parent:
            parent_map[child] = parent
    return parent_map


def find_clickable_ancestor(elem, parent_map: dict) -> tuple:
    """
    Find the nearest clickable ancestor of an element.
    Returns (ancestor_element, bounds_info) or (None, None) if not found.
    """
    current = elem
    while current is not None:
        if current.get('clickable') == 'true':
            bounds = parse_element_bounds(current.get('bounds', ''))
            if bounds:
                return (current, bounds)
        current = parent_map.get(current)
    return (None, None)


def find_clickable_siblings(elem, parent_map: dict) -> list:
    """
    Find clickable siblings of an element (same parent).
    Returns list of {'text': ..., 'x': ..., 'y': ...} for clickable siblings.
    Useful when target element is not clickable but siblings might be.
    """
    parent = parent_map.get(elem)
    if parent is None:
        return []
    
    siblings = []
    for child in parent:
        if child is elem:
            continue
        if child.get('clickable') == 'true':
            bounds = parse_element_bounds(child.get('bounds', ''))
            if bounds:
                text = child.get('text', '') or child.get('content-desc', '') or child.get('class', '').split('.')[-1]
                siblings.append({
                    'text': text,
                    'x': bounds[0],
                    'y': bounds[1]
                })
    return siblings

def find_element_in_hierarchy(hierarchy: str, text: str = None, content_desc: str = None, resource_id: str = None, case_sensitive: bool = False) -> dict:
    """
    Find element in UI hierarchy XML with SMART clickable detection.
    
    Key behavior:
    - If the matched element is clickable → returns its coordinates
    - If NOT clickable → searches UP the tree for nearest clickable ancestor
    - Returns the EFFECTIVE tap target, not just where the text lives
    - By default uses case-insensitive matching for robustness
    
    This is critical for UI patterns like:
    - Size selectors (text in TextView, clickable ViewGroup parent)
    - List items (text in child, row is clickable)
    - Buttons with icons + text (icon not clickable, container is)
    """
    try:
        root = ET.fromstring(hierarchy)
        parent_map = build_parent_map(root)
        
        def matches_text(elem_text: str, search_text: str) -> bool:
            """Check if text matches with optional case sensitivity."""
            if not elem_text or not search_text:
                return False
            if case_sensitive:
                return elem_text == search_text
            return elem_text.lower() == search_text.lower()
        
        def matches_contains(elem_text: str, search_text: str) -> bool:
            """Check if text contains search string (case insensitive)."""
            if not elem_text or not search_text:
                return False
            return search_text.lower() in elem_text.lower()
        
        def process_match(elem, match_info: dict) -> dict:
            """Process a matched element, finding clickable target if needed."""
            is_clickable = elem.get('clickable') == 'true'
            bounds = parse_element_bounds(elem.get('bounds', ''))
            
            if not bounds:
                return {'found': False, 'error': 'No bounds'}
            
            result = {
                'found': True,
                'x': bounds[0],
                'y': bounds[1],
                'width': bounds[2],
                'height': bounds[3],
                'class': elem.get('class'),
                'clickable': is_clickable,
                'resource_id': elem.get('resource-id', ''),
                **match_info
            }
            
            # If element itself is clickable, we're done
            if is_clickable:
                result['tap_target'] = 'self'
                return result
            
            # Element not clickable - look for clickable siblings first (better for size selectors)
            siblings = find_clickable_siblings(elem, parent_map)
            if siblings:
                result['tap_target'] = 'none'
                result['clickable_siblings'] = siblings
                return result
            
            # No siblings - try clickable ancestor as fallback
            ancestor, ancestor_bounds = find_clickable_ancestor(elem, parent_map)
            
            if ancestor is not None and ancestor_bounds:
                # Calculate distance between element and ancestor centers
                distance = ((bounds[0] - ancestor_bounds[0])**2 + (bounds[1] - ancestor_bounds[1])**2)**0.5
                
                # If ancestor is nearby (< 200 pixels), it's likely the intended tap target
                # (e.g., parent ViewGroup containing the text)
                if distance < 200:
                    result['x'] = ancestor_bounds[0]
                    result['y'] = ancestor_bounds[1]
                    result['width'] = ancestor_bounds[2]
                    result['height'] = ancestor_bounds[3]
                    result['clickable'] = True
                    result['tap_target'] = 'ancestor'
                    result['ancestor_class'] = ancestor.get('class')
                    return result
                else:
                    # Ancestor is far away (likely a dialog/overlay container)
                    # Keep original element coordinates - tap there even if not "clickable"
                    result['tap_target'] = 'self_forced'
                    result['note'] = f'Ancestor too far ({int(distance)}px), tapping element directly'
                    return result
            
            # No clickable ancestor found - element is truly not interactive
            result['tap_target'] = 'none'
            return result
        
        # PASS 1: Exact match on text attribute (highest priority)
        if text:
            for elem in root.iter():
                elem_text = elem.get('text', '')
                if matches_text(elem_text, text):
                    return process_match(elem, {'text': elem_text})
        
        # PASS 2: Search in content-desc (fallback for text search)
        if text:
            for elem in root.iter():
                elem_desc = elem.get('content-desc', '')
                if matches_contains(elem_desc, text):
                    return process_match(elem, {'content_desc': elem_desc, 'matched_via': 'content-desc'})
        
        # PASS 3: Search by content_desc parameter
        if content_desc:
            for elem in root.iter():
                elem_desc = elem.get('content-desc', '')
                if matches_contains(elem_desc, content_desc):
                    return process_match(elem, {'content_desc': elem_desc})
        
        # PASS 4: Search by resource_id parameter
        if resource_id:
            for elem in root.iter():
                elem_res_id = elem.get('resource-id', '')
                if elem_res_id and matches_contains(elem_res_id, resource_id):
                    return process_match(elem, {'resource_id': elem_res_id})
        
        return {'found': False}
    except Exception as e:
        return {'found': False, 'error': str(e)}

# === DEVICE TOOLS ===

@mcp.tool()
def list_devices() -> str:
    """List all connected Android devices"""
    adb = get_adb()
    devices = adb.list_devices()
    if not devices:
        return "No devices connected"
    return "\n".join([f"Device: {d['id']} - Status: {d['status']}" for d in devices])

@mcp.tool()
def get_device_info() -> str:
    """Get current device information"""
    adb = get_adb()
    info = adb.get_device_info()
    return f"Model: {info.get('model')}\nAndroid: {info.get('android_version')}\nSDK: {info.get('sdk_version')}\nScreen: {info.get('screen_size')}"

@mcp.tool()
def take_screenshot(output_path: str = "/tmp/screenshot.png") -> str:
    """Take a screenshot of the device"""
    adb = get_adb()
    path = adb.take_screenshot(output_path)
    return f"Screenshot saved at {path}"

# === APP CONTROL ===

@mcp.tool()
def launch_app(package_name: str = "") -> str:
    """
    Launch an Android application by package name.
    
    Args:
        package_name: Full package name. If empty, uses configured ECOMMERCE_PACKAGE_NAME from .env
    """
    from config import AndroidConfig
    
    if not package_name:
        package_name = AndroidConfig.get_ecommerce_package()
    
    adb = get_adb()
    adb.launch_app(package_name)
    return f"Launched {package_name}"

@mcp.tool()
def stop_app(package_name: str = "") -> str:
    """
    Stop an Android application.
    
    Args:
        package_name: Full package name. If empty, uses configured ECOMMERCE_PACKAGE_NAME from .env
    """
    from config import AndroidConfig
    
    if not package_name:
        package_name = AndroidConfig.get_ecommerce_package()
    
    adb = get_adb()
    adb.stop_app(package_name)
    return f"Stopped {package_name}"

@mcp.tool()
def get_current_activity() -> str:
    """Get the currently visible activity"""
    adb = get_adb()
    activity = adb.get_current_activity()
    return f"Current activity: {activity}"

# === INTERACTION TOOLS ===

@mcp.tool()
def tap(x: int, y: int, verify: bool = False) -> str:
    """
    Tap at screen coordinates.
    
    Args:
        x: X coordinate in pixels
        y: Y coordinate in pixels  
        verify: If True, checks if screen changed after tap
    
    Returns tap result. If verify=True, also reports if screen state changed.
    """
    adb = get_adb()
    
    if verify:
        hierarchy_before = adb.get_ui_hierarchy()
        before_hash = hash(hierarchy_before)
    
    adb.tap(x, y)
    
    if verify:
        time.sleep(1.5)
        hierarchy_after = adb.get_ui_hierarchy()
        after_hash = hash(hierarchy_after)
        
        if after_hash != before_hash:
            return f"✅ Tapped ({x},{y}). Screen changed."
        else:
            return f"⚠️ Tapped ({x},{y}). Screen unchanged - tap may have missed."
    
    return f"Tapped ({x},{y})"

@mcp.tool()
def swipe(x1: int, y1: int, x2: int, y2: int, duration: int = 300) -> str:
    """Swipe gesture from one point to another"""
    adb = get_adb()
    adb.swipe(x1, y1, x2, y2, duration)
    return f"Swiped from ({x1},{y1}) to ({x2},{y2})"

@mcp.tool()
def scroll(direction: str = "down", amount: str = "medium") -> str:
    """
    Scroll the screen in a direction.
    
    Args:
        direction: "up", "down", "left", "right"
        amount: "small" (25%), "medium" (50%), "large" (75%)
    
    More intuitive than raw swipe coordinates.
    """
    adb = get_adb()
    screen_size = adb.get_device_info().get('screen_size', '1080x1920')
    width, height = map(int, screen_size.split('x'))
    
    distances = {"small": 0.25, "medium": 0.5, "large": 0.75}
    distance_pct = distances.get(amount, 0.5)
    
    center_x, center_y = width // 2, height // 2
    
    if direction == "down":
        y1 = int(height * (0.5 + distance_pct/2))
        y2 = int(height * (0.5 - distance_pct/2))
        adb.swipe(center_x, y1, center_x, y2, 300)
    elif direction == "up":
        y1 = int(height * (0.5 - distance_pct/2))
        y2 = int(height * (0.5 + distance_pct/2))
        adb.swipe(center_x, y1, center_x, y2, 300)
    elif direction == "left":
        x1 = int(width * (0.5 + distance_pct/2))
        x2 = int(width * (0.5 - distance_pct/2))
        adb.swipe(x1, center_y, x2, center_y, 300)
    elif direction == "right":
        x1 = int(width * (0.5 - distance_pct/2))
        x2 = int(width * (0.5 + distance_pct/2))
        adb.swipe(x1, center_y, x2, center_y, 300)
    else:
        return f"Unknown direction: {direction}. Use up/down/left/right."
    
    return f"Scrolled {direction} ({amount})"

@mcp.tool()
def type_text(text: str, press_enter: bool = False) -> str:
    """
    Type text into the currently focused field.
    
    Args:
        text: Text to type
        press_enter: If True, presses Enter after typing
    """
    adb = get_adb()
    adb.input_text(text)
    if press_enter:
        adb.press_key("KEYCODE_ENTER")
        return f"Typed '{text}' + Enter"
    return f"Typed '{text}'"

@mcp.tool()
def press_back() -> str:
    """Press the back button"""
    adb = get_adb()
    adb.press_key("KEYCODE_BACK")
    return "Pressed back"

@mcp.tool()
def press_home() -> str:
    """Press the home button"""
    adb = get_adb()
    adb.press_key("KEYCODE_HOME")
    return "Pressed home"

@mcp.tool()
def vision_tap(text: str, save_annotated: bool = True) -> str:
    """
    VISION-BASED TAP: Find and tap text using AI image analysis.
    Use when text is visible on screen but NOT found in XML hierarchy.
    
    Args:
        text: Text to find and tap (e.g., "L" for size, "Add to cart")
        save_annotated: Save screenshot with X mark at tap location
    """
    import os
    from core.gemini import get_model
    from PIL import Image, ImageDraw
    
    adb = get_adb()
    
    # Take screenshot
    screenshot_path = "/tmp/vision_tap.png"
    adb.take_screenshot(screenshot_path)
    
    # Get screen dimensions
    img = Image.open(screenshot_path)
    screen_width, screen_height = img.size
    
    # Use Gemini Vision to find the text
    model = get_model()
    
    prompt = f"""Analyze this mobile app screenshot and find the text "{text}".

CRITICAL: Return ONLY a JSON object:
{{
    "found": true/false,
    "position_description": "text describing exact location (e.g., 'center of screen', 'top-left', '60% from top, centered horizontally')",
    "x_percent": <percentage 0-100 from left edge>,
    "y_percent": <percentage 0-100 from top edge>,
    "confidence": "high/medium/low",
    "nearby_elements": "what's around it (helps confirm location)"
}}

Guidelines:
- Screen size: {screen_width}x{screen_height}
- Be VERY precise with percentages - this is critical for tap accuracy
- If "{text}" appears multiple times, choose the LARGEST or most centered one
- Consider button size: give center of button, not edge of text
- Example: if "M" button is at 50% horizontally, 40% vertically → x_percent=50, y_percent=40

Return ONLY the JSON, no other text."""

    try:
        # Load image for Gemini
        img_for_gemini = Image.open(screenshot_path)
        response = model.generate_content([prompt, img_for_gemini])
        response_text = response.text.strip()
        
        # Parse JSON response
        import json
        # Extract JSON from response (handle markdown code blocks)
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0].strip()
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0].strip()
        
        result = json.loads(response_text)
        
        if result.get("found"):
            x_percent = float(result["x_percent"])
            y_percent = float(result["y_percent"])
            confidence = result.get("confidence", "unknown")
            
            # Convert percentages to pixels
            x = int((x_percent / 100.0) * screen_width)
            y = int((y_percent / 100.0) * screen_height)
            
            # Validate coordinates
            if 0 <= x <= screen_width and 0 <= y <= screen_height:
                # Save annotated screenshot BEFORE tapping
                if save_annotated:
                    try:
                        annotated_img = img.copy()
                        draw = ImageDraw.Draw(annotated_img)
                        
                        # Draw red X at tap location
                        mark_size = 30
                        draw.line([(x-mark_size, y-mark_size), (x+mark_size, y+mark_size)], fill='red', width=5)
                        draw.line([(x-mark_size, y+mark_size), (x+mark_size, y-mark_size)], fill='red', width=5)
                        
                        # Draw circle around X
                        draw.ellipse([(x-mark_size-5, y-mark_size-5), (x+mark_size+5, y+mark_size+5)], outline='red', width=3)
                        
                        # Save to executions folder
                        annotated_path = screenshot_path.replace(".png", "_ANNOTATED.png")
                        annotated_img.save(annotated_path)
                        print(f"📍 Annotated screenshot saved: {annotated_path}")
                    except Exception as e:
                        print(f"⚠️ Could not save annotated screenshot: {e}")
                
                # Get screen state BEFORE tap for verification
                hierarchy_before = adb.get_ui_hierarchy()
                before_hash = hash(hierarchy_before)
                before_elements = []
                try:
                    root = ET.fromstring(hierarchy_before)
                    for elem in root.iter():
                        txt = elem.get('text', '')
                        if txt and elem.get('clickable') == 'true':
                            before_elements.append(txt)
                except:
                    pass
                
                # Perform tap
                adb.tap(x, y)
                time.sleep(2)  # Wait for screen transition
                
                # Verify screen changed
                hierarchy_after = adb.get_ui_hierarchy()
                after_hash = hash(hierarchy_after)
                after_elements = []
                try:
                    root = ET.fromstring(hierarchy_after)
                    for elem in root.iter():
                        txt = elem.get('text', '')
                        if txt and elem.get('clickable') == 'true':
                            after_elements.append(txt)
                except:
                    pass
                
                new_elements = [e for e in after_elements if e not in before_elements]
                disappeared = [e for e in before_elements if e not in after_elements]
                
                result = f"✅ Found '{text}' at {x_percent:.1f}%,{y_percent:.1f}% → ({x},{y}) with {confidence} confidence. Tapped.\n"
                if save_annotated:
                    result += "Annotated screenshot saved.\n"
                
                # FIXED: Any XML hash change = valid state change
                if after_hash != before_hash:
                    result += "✅ Screen changed.\n"
                    if new_elements[:2]:
                        result += f"New: {', '.join(new_elements[:2])}\n"
                    if disappeared[:2]:
                        result += f"Gone: {', '.join(disappeared[:2])}"
                else:
                    result += "❌ No change. Tap failed."
                
                return result
            else:
                return f"❌ Vision percentages ({x_percent}%, {y_percent}%) resulted in invalid coordinates ({x}, {y})"
        else:
            return f"❌ Vision could not find '{text}' on screen. Try get_screen(use_vision=True) to see what's visible."
            
    except Exception as e:
        return f"❌ Error using vision to find '{text}': {str(e)}"

@mcp.tool()
def press_enter() -> str:
    """Press the enter key."""
    adb = get_adb()
    adb.press_key("KEYCODE_ENTER")
    return "Pressed enter key"

@mcp.tool()
def wait_seconds(seconds: int) -> str:
    """
    Wait for specified number of seconds.
    Useful for:
    - Letting animations complete (modals, size selectors)
    - Waiting for slow UI transitions
    - Giving time for content to load
    
    Example: wait_seconds(3) after selecting size to let modal close
    """
    time.sleep(seconds)
    return f"Waited {seconds} seconds"

# === UI ANALYSIS ===

@mcp.tool()
def get_ui_hierarchy() -> str:
    """Get current UI hierarchy (XML)"""
    adb = get_adb()
    return adb.get_ui_hierarchy()

@mcp.tool()
def find_and_tap(text: str = None, content_desc: str = None, resource_id: str = None, fallback_to_vision: bool = False) -> str:
    """
    SMART TAP: Finds element by text/description and taps the correct target.
    
    Key behavior:
    - If element is clickable → taps it directly
    - If element is NOT clickable → finds and taps the nearest clickable ancestor
    - This handles cases like size selectors where text is in a non-clickable TextView
      but the parent ViewGroup is the actual tap target
    
    Args:
        text: Text to search for (case-insensitive)
        content_desc: Content description to search for
        resource_id: Resource ID to search for
        fallback_to_vision: If True and not found in XML, use AI vision to locate (slower)
    
    Returns detailed info about what was tapped for debugging.
    """
    if not any([text, content_desc, resource_id]):
        return "Error: Must provide text, content_desc, or resource_id"
    
    adb = get_adb()
    hierarchy = adb.get_ui_hierarchy()
    
    result = find_element_in_hierarchy(hierarchy, text, content_desc, resource_id)
    search_term = text or content_desc or resource_id
    
    if result.get('found'):
        x, y = result['x'], result['y']
        tap_target = result.get('tap_target', 'self')
        
        # Check if we have clickable siblings (for size selectors like S/M/L)
        clickable_siblings = result.get('clickable_siblings', [])
        
        # Only block tap if siblings look like SIZE SELECTORS (short single-char options)
        # Don't block for navigation bars, tabs, or other unrelated elements
        should_block = False
        if clickable_siblings and not result.get('clickable') and tap_target == 'none':
            sibling_texts = [s['text'] for s in clickable_siblings if s['text']]
            
            # Size selectors have specific patterns:
            # 1. Very short texts (1-3 chars like S, M, L, XL, XXL)
            # 2. All siblings are similar short lengths
            # 3. Search term is also short (likely a size)
            is_size_pattern = (
                len(search_term) <= 3 and  # Searching for something short like "M"
                all(len(s) <= 4 for s in sibling_texts) and  # All siblings are short
                len(sibling_texts) >= 2  # At least 2 alternatives
            )
            
            if is_size_pattern:
                should_block = True
                siblings_info = ", ".join([f"'{s['text']}' at ({s['x']},{s['y']})" for s in clickable_siblings[:5]])
                return f"⚠️ '{search_term}' found but NOT CLICKABLE (unavailable). Clickable alternatives: {siblings_info}. Use tap() on one of these coordinates."
        
        # Tap the element - even if not marked clickable (many apps use touch listeners)
        adb.tap(x, y)
        time.sleep(1.5)  # Wait for UI transitions
        
        if result.get('clickable'):
            return f"✅ Tapped '{search_term}' at ({x},{y}). Target: {tap_target}"
        elif tap_target == 'ancestor':
            return f"✅ Tapped clickable ancestor of '{search_term}' at ({x},{y})"
        elif tap_target == 'self_forced':
            note = result.get('note', 'element tapped directly')
            return f"✅ Tapped '{search_term}' at ({x},{y}) [{note}]"
        else:
            # Element found but not marked clickable - tap anyway (often works)
            return f"✅ Tapped '{search_term}' at ({x},{y}) [element may not be marked clickable in XML]"
    
    # Not found in XML - try vision if enabled
    if fallback_to_vision and text:
        return vision_tap(text)
    
    return f"❌ '{search_term}' not found. Use get_screen() to see available elements, or try fallback_to_vision=True."

@mcp.tool()
def wait_for(text: str, timeout: int = 5) -> str:
    """
    Wait until text appears on screen (up to timeout seconds).
    Useful for verifying actions completed or waiting for content to load.
    """
    adb = get_adb()
    
    start_time = time.time()
    while time.time() - start_time < timeout:
        hierarchy = adb.get_ui_hierarchy()
        if text.lower() in hierarchy.lower():
            return f"✅ Found '{text}'"
        time.sleep(0.5)
    
    return f"❌ '{text}' not found after {timeout}s"

@mcp.tool()
def dismiss_popup() -> str:
    """
    Automatically dismiss common popups (Close, Dismiss, X buttons).
    Checks both English and Spanish. Case-insensitive matching.
    """
    adb = get_adb()
    hierarchy = adb.get_ui_hierarchy()
    
    # Common dismiss texts (case-insensitive via find_element_in_hierarchy)
    dismiss_texts = ["Close", "Dismiss", "X", "Cerrar", "Cancelar", "No thanks", "Skip", "OK", "Accept", "Got it"]
    
    for text in dismiss_texts:
        result = find_element_in_hierarchy(hierarchy, text=text)  # Already case-insensitive
        if result.get('found'):
            x, y = result['x'], result['y']
            adb.tap(x, y)
            return f"Dismissed popup using '{text}' button"
    
    return "No popup dismiss button found"

@mcp.tool()
def get_screen(use_vision: bool = False) -> str:
    """
    Analyze current screen. Returns clickable elements with coordinates.
    
    Args:
        use_vision: If True, adds AI visual context (slower, more tokens).
    
    Returns list of elements: "1. Label [tap-parent] (x,y)"
    - [tap-parent] = tap goes to clickable ancestor
    - [not-clickable] = can't be tapped
    """
    adb = get_adb()
    
    # Always get XML hierarchy (cheap)
    hierarchy = adb.get_ui_hierarchy()
    
    try:
        root = ET.fromstring(hierarchy)
        parent_map = build_parent_map(root)
        elements = []
        
        for elem in root.iter():
            text = elem.get('text', '')
            content_desc = elem.get('content-desc', '')
            is_clickable = elem.get('clickable') == 'true'
            bounds = elem.get('bounds', '')
            class_name = elem.get('class', '')
            
            coords = parse_element_bounds(bounds)
            if not coords:
                continue
            
            # Skip elements with no useful info (no text, no desc, not clickable)
            if not (text or content_desc or is_clickable):
                continue
            
            # Determine the effective tap target
            effective_clickable = is_clickable
            effective_coords = coords
            tap_target = 'self' if is_clickable else 'none'
            
            # For non-clickable elements with text, find clickable ancestor
            if not is_clickable and (text or content_desc):
                ancestor, ancestor_bounds = find_clickable_ancestor(elem, parent_map)
                if ancestor is not None and ancestor_bounds:
                    effective_clickable = True
                    effective_coords = ancestor_bounds
                    tap_target = 'ancestor'
            
            # Get label: prefer text, then desc, then class
            label = text or content_desc or f"[{class_name.split('.')[-1] if class_name else 'Unknown'}]"
            has_text = bool(text or content_desc)
            
            elements.append({
                'label': label,
                'x': effective_coords[0],
                'y': effective_coords[1],
                'clickable': effective_clickable,
                'tap_target': tap_target,
                'class': class_name,
                'has_text': has_text
            })
        
        # Smart deduplication: prefer meaningful elements over generic ones
        # Group by coordinates and keep the BEST label
        coord_map = {}
        
        # Labels to ignore (generic, meaningless)
        ignore_labels = {'no description', 'no desc', '', ' '}
        
        def is_meaningful_label(label: str) -> bool:
            """Check if label is meaningful (not generic placeholder)."""
            return label.lower().strip() not in ignore_labels and not label.startswith('[')
        
        def element_score(elem) -> tuple:
            """Score an element for deduplication priority.
            Higher score = better element to keep.
            Priority: meaningful text > clickable > generic
            """
            is_meaningful = is_meaningful_label(elem['label'])
            has_real_text = elem['has_text'] and is_meaningful
            
            # Scoring priority:
            # 1. Meaningful text + clickable = best (3)
            # 2. Meaningful text only = good (2) 
            # 3. Clickable only = ok (1)
            # 4. Neither = worst (0)
            if has_real_text and elem['clickable']:
                base_score = 3
            elif has_real_text:
                base_score = 2
            elif elem['clickable'] and is_meaningful:
                base_score = 1
            else:
                base_score = 0
            
            return (base_score, len(elem['label']) if is_meaningful else 0)
        
        for elem in elements:
            key = (elem['x'], elem['y'])
            if key not in coord_map:
                coord_map[key] = elem
            else:
                existing = coord_map[key]
                # Compare scores - higher wins
                if element_score(elem) > element_score(existing):
                    coord_map[key] = elem
        
        unique_elements = list(coord_map.values())
        
        # Count clickable elements for smart fallback
        clickable_count = sum(1 for e in unique_elements if e['clickable'])
        
        # SMART FALLBACK: If no clickable elements found, auto-enable vision
        auto_vision = False
        if clickable_count == 0 and not use_vision:
            auto_vision = True
            use_vision = True
        
        # MINIMAL output but COMPLETE
        result = "SCREEN:\n"
        
        if unique_elements:
            for i, elem in enumerate(unique_elements, 1):
                # Show clickability status clearly
                if elem['clickable']:
                    if elem['tap_target'] == 'ancestor':
                        marker = " [tap-parent]"
                    else:
                        marker = ""
                else:
                    marker = " [not-clickable]"
                result += f"{i}. {elem['label']}{marker} ({elem['x']},{elem['y']})\n"
        else:
            result += "No elements detected via XML\n"
        
        # Visual context if requested OR auto-triggered - ULTRA SHORT to save tokens
        if use_vision:
            try:
                from core.gemini import get_model
                from PIL import Image
                
                screenshot_path = "/tmp/get_screen.png"
                adb.take_screenshot(screenshot_path)
                
                img = Image.open(screenshot_path)
                model = get_model()
                
                # Different prompt based on context
                if auto_vision:
                    # More detailed prompt when XML failed
                    prompt = "List all buttons/links visible. Format: name (position). Max 10 items."
                else:
                    # ULTRA SHORT prompt for minimal response
                    prompt = "Screen type? (home/search/product/cart/menu). 5 words max."
                
                response = model.generate_content([prompt, img])
                visual_description = response.text.strip()[:200]  # Max 200 chars for auto
                
                if auto_vision:
                    result += f"\n[Vision fallback - XML found nothing clickable]\n{visual_description}\n"
                else:
                    result += f"\n[{visual_description[:50]}]\n"
                
            except Exception as e:
                if auto_vision:
                    result += f"\n[Vision fallback failed: {str(e)[:50]}]\n"
        
        return result
        
    except Exception as e:
        return f"❌ Error analyzing screen: {str(e)}"

@mcp.tool()
def scroll_until_found(text: str, direction: str = "down", max_scrolls: int = 10) -> str:
    """
    Intelligent scroll: scrolls until element appears or reaches end.
    Automatically detects end of list.
    """
    import time
    adb = get_adb()
    
    screen_size = adb.get_device_info().get('screen_size', '1080x1920')
    width, height = map(int, screen_size.split('x'))
    
    x_center = width // 2
    
    if direction == "down":
        y_start, y_end = int(height * 0.7), int(height * 0.3)
    else:
        y_start, y_end = int(height * 0.3), int(height * 0.7)
    
    previous_hierarchy = None
    
    for i in range(max_scrolls):
        # Check if element is visible
        hierarchy = adb.get_ui_hierarchy()
        
        if text.lower() in hierarchy.lower():
            return f"Found '{text}' after {i} scrolls"
        
        # Check if reached end
        if previous_hierarchy == hierarchy:
            return f"Reached end of list. '{text}' not found."
        
        previous_hierarchy = hierarchy
        
        # Scroll
        adb.swipe(x_center, y_start, x_center, y_end, 300)
        time.sleep(0.5)
    
    return f"Not found after {max_scrolls} scrolls"

# === PROMPTS (Task templates for the agent) ===

@mcp.prompt()
def search_product(product: str = Field(description="Product name to search for (e.g., 'vestido', 'camisa')")) -> str:
    """Search for a specific product in the e-commerce app.
    
    This prompt guides the AI through:
    1. Opening the app
    2. Finding and tapping the search icon
    3. Typing the product name
    4. Showing the results
    """
    return f"""Task: Search for "{product}" in the e-commerce app.

Steps to follow:
1. First, launch the app using launch_app()
2. Wait for the app to load (get_screen to see current state)
3. Find and tap the search icon/button
4. Input the text "{product}"
5. Press enter to search
6. Show me the search results

Be concise and efficient. Use XML tools first (get_screen), escalate to vision only if needed."""

@mcp.prompt()
def add_to_cart_flow(
    product: str = Field(description="Product name to search"),
    size: str = Field(default="M", description="Size to select (XS, S, M, L, XL)"),
    position: int = Field(default=1, description="Product position in grid (1, 2, 3, etc.)")
) -> str:
    """Add a specific product with size to cart.
    
    Agent explores UI and figures out the e-commerce flow autonomously.
    """
    return f"""Add "{product}" (size {size}) to the shopping cart.

Target: Item #{position} from search results.

Outcome expected: Product should be in cart with size {size} selected.

Explore the app, understand the UI patterns, and complete this task using the available tools."""

@mcp.prompt()
def view_cart_summary() -> str:
    """Open the shopping cart and show what's inside.
    
    This prompt helps you:
    1. Navigate to the cart
    2. List all items in the cart
    3. Show quantities and sizes
    """
    return """Show me what's in the shopping cart.

Find the cart, open it, and give me a complete summary of:
- Items
- Sizes  
- Quantities
- Prices

Explore and report."""

@mcp.prompt()
def navigate_category(category: str = Field(description="Category name like WOMAN, MAN, DRESS, SHIRTS")) -> str:
    """Explore app and find a specific category.
    
    Agent discovers navigation structure.
    """
    return f"""Navigate to the "{category}" category.

Goal: Show me products from this category.

Explore the app structure, find the navigation, and get to this category."""

@mcp.prompt()
def explore_app() -> str:
    """Free exploration - no specific goal.
    
    Let the agent explore the app structure and discover features autonomously.
    """
    return """Explore the app freely.

Your mission: Discover and report:
- Main navigation structure
- Available categories
- Key features you find
- Interesting UI patterns

IMPORTANT: If get_screen() only shows bottom tabs (Home, Search, MENU), use get_screen(use_vision=True) to see the actual content above the tabs.

You are autonomous. Explore, click around, see what you discover. Report your findings."""

@mcp.prompt()
def complete_shopping_test(
    product: str = Field(description="Product to search"),
    size: str = Field(default="S", description="Size to add")
) -> str:
    """Complete e-commerce test: search → add to cart → view cart → verify.
    
    This is a full end-to-end test that verifies:
    - Search functionality
    - Product selection
    - Size selection
    - Add to cart
    - Cart navigation
    - Cart verification
    """
    return f"""Complete shopping mission: Buy "{product}" size {size}.

Your objectives:
1. Find the product in the app
2. Add it to cart with the correct size
3. Navigate to the cart
4. Verify it's there and report the cart status

You are autonomous. Explore the UI, make decisions, and complete this end-to-end flow.

At the end, report:
✅ What worked
❌ What didn't work
📊 Cart contents
💰 Total price (if visible)

Use your intelligence to navigate this app."""

if __name__ == "__main__":
    mcp.run(transport="stdio")
