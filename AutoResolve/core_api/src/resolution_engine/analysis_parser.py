import re
from typing import Any


def parse_claude_analysis(analysis: str) -> dict[str, Any]:
    """Parse Claude's analysis into structured sections."""

    sections = {
        "immediate_actions": [],
        "root_cause": [],
        "impact": [],
        "remediation": [],
        "monitoring": [],
        "automation": [],
        "follow_up": [],
        "confidence_score": 0.85,
        "risk_level": "medium",
        "commands": []
    }

    # Section patterns
    section_patterns = {
        "immediate_actions": r"(?:IMMEDIATE ACTIONS?|🎯.*IMMEDIATE.*?)[\s:]*\n(.*?)(?=\n\d+\.|🔍|💥|🛠️|📊|🚀|📝|$)",
        "root_cause": r"(?:ROOT CAUSE.*?|🔍.*ROOT CAUSE.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|💥|🛠️|📊|🚀|📝|$)",
        "impact": r"(?:IMPACT.*?|💥.*IMPACT.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|🛠️|📊|🚀|📝|$)",
        "remediation": r"(?:REMEDIATION.*?|🛠️.*REMEDIATION.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|💥|📊|🚀|📝|$)",
        "monitoring": r"(?:MONITORING.*?|📊.*MONITORING.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|💥|🛠️|🚀|📝|$)",
        "automation": r"(?:AUTOMATION.*?|🚀.*AUTOMATION.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|💥|🛠️|📊|📝|$)",
        "follow_up": r"(?:FOLLOW-?UP.*?|📝.*FOLLOW.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|💥|🛠️|📊|🚀|$)"
    }

    # Extract sections
    for section, pattern in section_patterns.items():
        match = re.search(pattern, analysis, re.DOTALL | re.IGNORECASE)
        if match:
            content = match.group(1).strip()
            # Split by newlines and clean up
            items = [line.strip() for line in content.split('\n') if line.strip()]
            # Remove numbering and clean up
            cleaned_items = []
            for item in items:
                # Remove leading numbers, bullets, etc.
                cleaned = re.sub(r'^[\d\-\*\•]+\.\s*', '', item)
                if cleaned and not cleaned.startswith(('🎯', '🔍', '💥', '🛠️', '📊', '🚀', '📝')):
                    cleaned_items.append(cleaned)
            sections[section] = cleaned_items

    # Extract all commands (bash/kubectl commands)
    command_pattern = r'(?:```(?:bash|sh)?\n(.*?)```|`([^`]+)`)'
    commands = []
    remediation_commands = []

    for match in re.finditer(command_pattern, analysis, re.DOTALL):
        if match.group(1):  # Multi-line code block
            cmds = [cmd.strip() for cmd in match.group(1).split('\n') if cmd.strip()]
            commands.extend(cmds)
        elif match.group(2):  # Inline code
            commands.append(match.group(2).strip())

    # Specifically extract remediation commands from the REMEDIATION section
    remediation_section = re.search(
        r"(?:REMEDIATION.*?|🛠️.*REMEDIATION.*?)[\s:]*\n(.*?)(?=\n\d+\.|🎯|🔍|💥|📊|🚀|📝|$)",
        analysis, re.DOTALL | re.IGNORECASE
    )

    if remediation_section:
        remediation_text = remediation_section.group(1)
        # Extract commands from remediation section specifically
        for match in re.finditer(command_pattern, remediation_text, re.DOTALL):
            if match.group(1):  # Multi-line code block
                cmds = [cmd.strip() for cmd in match.group(1).split('\n') if cmd.strip()]
                remediation_commands.extend(cmds)
            elif match.group(2):  # Inline code
                remediation_commands.append(match.group(2).strip())

    sections["commands"] = commands
    sections["remediation_commands"] = remediation_commands

    # Extract confidence score if mentioned
    confidence_match = re.search(r'(?:confidence|confident)[\s:]*(\d+)%', analysis, re.IGNORECASE)
    if confidence_match:
        sections["confidence_score"] = int(confidence_match.group(1)) / 100.0

    # Extract risk level if mentioned
    risk_match = re.search(r'(?:risk|severity)[\s:]*(?:is\s+)?(\w+)', analysis, re.IGNORECASE)
    if risk_match:
        risk = risk_match.group(1).lower()
        if risk in ["low", "medium", "high", "critical"]:
            sections["risk_level"] = risk

    return sections
