#!/usr/bin/env python3
"""
VIVIAN SPENCER - DISCORD BOT (COMPLETE ENHANCED VERSION)
PR & Communications Specialist with Full Calendar Integration & Rose Coordination
Based on Rose's proven architecture with work calendar focus and PR specialization
"""
import pytz
import discord
from discord.ext import commands
import os
import asyncio
import aiohttp
import json
import time
import re
from dotenv import load_dotenv
from openai import OpenAI
from google.oauth2.credentials import Credentials as OAuthCredentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import traceback
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

# Load environment variables
load_dotenv()

# Vivian's PR & Communications configuration
ASSISTANT_NAME = "Vivian Spencer"
ASSISTANT_ROLE = "PR & Communications Specialist (Complete Enhanced)"
ALLOWED_CHANNELS = ['social-overview', 'news-feed', 'external-communications', 'project-overview', 'work-inbox', 'meeting-notes', 'general', 'fabrics']

# Vivian configuration for Universal Status System
VIVIAN_CONFIG = {
    "name": "Vivian Spencer",
    "role": "PR & Communications Specialist",
    "description": "Strategic communications expert with work calendar integration, PR research, and Rose coordination capabilities",
    "emoji": "💼",
    "color": 0x0F4C75,  # Sapphire blue for PR/Communications
    "specialties": [
        "💼 PR Strategy & Communications",
        "📅 Work Calendar Integration", 
        "📊 Media Relations & Research",
        "🎯 Stakeholder Management",
        "🤝 Rose Executive Coordination"
    ],
    "capabilities": [
        "Work-focused calendar coordination with PR context",
        "Strategic PR research and news monitoring",
        "Communications planning and stakeholder messaging",
        "Meeting preparation and media intelligence",
        "Rose integration for comprehensive executive assistance"
    ],
    "example_requests": [
        "@Vivian give me my work briefing with PR context",
        "@Vivian research crisis communication strategies",
        "@Vivian what's on my work calendar today?",
        "@Vivian monitor news about our industry",
        "@Vivian export my work data for Rose",
        "@Vivian help me prepare for today's stakeholder meeting"
    ],
    "commands": [
        "!work-briefing - Work morning briefing with PR context",
        "!work-today - Today's work schedule",
        "!work-upcoming [days] - Upcoming work events (default: 7)",
        "!work-schedule [timeframe] - Flexible work schedule view",
        "!tasks - Recurring routines & to-dos due today",
        "!add-task <desc> | <freq> [| time] [| date] - Add a routine/to-do",
        "!done <task> - Mark a task done for today",
        "!add-event <title> | <date> [| time] [| recurrence] - Add a calendar event",
        "!pr-research <query> - Strategic PR research",
        "!news-monitor <query> - News monitoring and analysis",
        "!communications <topic> - Communications strategy insights",
        "!export-for-rose - Export work data for Rose coordination",
        "!status - Show system status",
        "!ping - Test connectivity",
        "!help - Show this help message"
    ],
    "channels": ['social-overview', 'news-feed', 'external-communications', 'project-overview', 'work-inbox', 'meeting-notes', 'general', 'fabrics']
}

# Constants for reducing redundant messaging
CALENDAR_UNAVAILABLE_MSG = "Work calendar integration not available"

ASSISTANT_CONFIG = VIVIAN_CONFIG

# Environment variables with fallbacks
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN") or os.getenv("VIVIAN_DISCORD_TOKEN")
ASSISTANT_ID = os.getenv("VIVIAN_ASSISTANT_ID") or os.getenv("ASSISTANT_ID")
BRAVE_API_KEY = os.getenv('BRAVE_API_KEY')
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Work Calendar integration (OAuth2 like Rose)
GMAIL_TOKEN_JSON = os.getenv('GMAIL_TOKEN_JSON')
GMAIL_WORK_CALENDAR_ID = os.getenv('GMAIL_WORK_CALENDAR_ID')  # Work calendar only

# OAuth scopes (same as Rose to avoid token refresh issues)
CALENDAR_SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/gmail.send',
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/drive.readonly',
    # NOTE: full (non-readonly) spreadsheets scope is required so Vivian can
    # write task completions back to the Tasks tab. Reads work with either
    # scope, but marking tasks done / adding tasks needs write access.
    # If the existing OAuth token was minted with spreadsheets.readonly,
    # re-authorize GMAIL_TOKEN_JSON to grant this scope (writes will 403 until then).
    'https://www.googleapis.com/auth/spreadsheets'
]

# Validate critical environment variables
if not DISCORD_TOKEN:
    print("❌ CRITICAL: DISCORD_TOKEN not found in environment variables")
    exit(1)

if not OPENAI_API_KEY:
    print("❌ CRITICAL: OPENAI_API_KEY not found in environment variables")
    exit(1)

if not ASSISTANT_ID:
    print("❌ CRITICAL: VIVIAN_ASSISTANT_ID not found in environment variables")
    exit(1)

# Discord setup
try:
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix='!', intents=intents, help_command=None)
    
    # Scheduler for automated briefings
    scheduler = AsyncIOScheduler(timezone=pytz.timezone('America/Toronto'))
except Exception as e:
    print(f"❌ CRITICAL: Discord bot initialization failed: {e}")
    exit(1)

# OpenAI setup
try:
    client = OpenAI(api_key=OPENAI_API_KEY)
except Exception as e:
    print(f"❌ CRITICAL: OpenAI client initialization failed: {e}")
    exit(1)

# Google Calendar and Gmail setup (OAuth2 like Rose)
calendar_service = None
gmail_service = None
accessible_calendars = []

def initialize_google_services():
    """Initialize Google Calendar and Gmail services using OAuth2 credentials"""
    global calendar_service, gmail_service, accessible_calendars
    
    print("🔧 Initializing Google Calendar with OAuth2...")
    
    if not GMAIL_TOKEN_JSON:
        print("❌ No OAuth token found - Calendar service disabled")
        print("   Use Rose's OAuth token (GMAIL_TOKEN_JSON)")
        return False
    
    try:
        # Parse OAuth token (same as Rose)
        token_info = json.loads(GMAIL_TOKEN_JSON)
        
        # Create OAuth credentials for calendar only
        oauth_credentials = OAuthCredentials.from_authorized_user_info(
            token_info, CALENDAR_SCOPES
        )
        
        if not oauth_credentials:
            print("❌ Failed to create OAuth credentials")
            return False
        
        # Handle token refresh if needed
        if oauth_credentials.expired and oauth_credentials.refresh_token:
            try:
                print("🔄 Refreshing OAuth token...")
                oauth_credentials.refresh(Request())
                print("✅ OAuth token refreshed successfully")
            except Exception as refresh_error:
                print(f"❌ Token refresh failed: {refresh_error}")
                print("ℹ️  This is likely because the token was created with different scopes")
                print("ℹ️  Continuing with existing token (may still work)...")
                # Don't return False - try to continue with existing token
        
        # Check if credentials are valid (even if refresh failed)
        if not oauth_credentials.valid:
            if oauth_credentials.expired:
                print("❌ OAuth credentials are expired and refresh failed")
                print("ℹ️  You may need to re-authorize Rose's OAuth token")
            else:
                print("❌ OAuth credentials are invalid")
            return False
        
        # Initialize calendar and Gmail services
        calendar_service = build('calendar', 'v3', credentials=oauth_credentials)
        gmail_service = build('gmail', 'v1', credentials=oauth_credentials)
        print("✅ OAuth Calendar and Gmail services initialized")
        
        # Test work calendar and Gmail access
        test_work_calendar_access()
        test_gmail_access()
        
        return True
        
    except json.JSONDecodeError:
        print("❌ Invalid JSON in GMAIL_TOKEN_JSON")
        return False
    except Exception as e:
        print(f"❌ Google Calendar initialization error: {e}")
        return False

def test_work_calendar_access():
    """Test access to work calendar only"""
    global accessible_calendars
    
    if not calendar_service:
        return
    
    accessible_calendars = []
    
    if not GMAIL_WORK_CALENDAR_ID:
        print("⚠️ 💼 Work Calendar: No calendar ID configured (GMAIL_WORK_CALENDAR_ID)")
        return
        
    try:
        # Test work calendar access
        calendar_info = calendar_service.calendars().get(calendarId=GMAIL_WORK_CALENDAR_ID).execute()
        accessible_calendars.append(("💼 Work Calendar", GMAIL_WORK_CALENDAR_ID))
        print(f"✅ 💼 Work Calendar accessible: {calendar_info.get('summary', 'Work Calendar')}")
        
    except HttpError as e:
        if e.resp.status == 404:
            print(f"❌ 💼 Work Calendar: Calendar not found (404)")
        elif e.resp.status == 403:
            print(f"❌ 💼 Work Calendar: Access forbidden (403)")
        else:
            print(f"❌ 💼 Work Calendar: HTTP error {e.resp.status}")
    except Exception as e:
        print(f"❌ 💼 Work Calendar: Error testing access - {e}")
    
    print(f"📅 Work calendar accessible: {'✅ Yes' if accessible_calendars else '❌ No'}")

def test_gmail_access():
    """Test Gmail API access"""
    global gmail_service
    
    if not gmail_service:
        return
    
    try:
        # Test Gmail access by getting user profile
        profile = gmail_service.users().getProfile(userId='me').execute()
        email_address = profile.get('emailAddress', 'Unknown')
        print(f"✅ 📧 Gmail accessible: {email_address}")
        
        # Test inbox access
        messages = gmail_service.users().messages().list(userId='me', maxResults=1).execute()
        message_count = messages.get('resultSizeEstimate', 0)
        print(f"✅ 📧 Gmail inbox accessible: {message_count} messages")
        
    except Exception as e:
        print(f"❌ 📧 Gmail: Error testing access - {e}")

# Initialize Google services on startup
initialize_google_services()

# Memory and duplicate prevention systems
user_conversations = {}
processing_messages = set()
last_response_time = {}

print(f"💼 Starting {ASSISTANT_NAME} - {ASSISTANT_ROLE}...")

# ============================================================================
# EMAIL AND CALENDAR FUNCTIONS (Vivian's Specialty)
# ============================================================================

def get_priority_emails(max_emails=5):
    """Get priority emails for briefing - unread, important, recent"""
    if not gmail_service:
        return "📧 **Priority Emails:** Gmail integration not available"
    
    try:
        # Search for unread emails from today
        import datetime
        today = datetime.datetime.now().strftime('%Y/%m/%d')
        
        # Query for recent unread emails
        query = f'is:unread after:{today}'
        
        messages_result = gmail_service.users().messages().list(
            userId='me',
            q=query,
            maxResults=max_emails
        ).execute()
        
        messages = messages_result.get('messages', [])
        
        if not messages:
            return "📧 **Priority Emails:** No unread emails today"
        
        email_summaries = []
        for msg in messages[:max_emails]:
            try:
                message = gmail_service.users().messages().get(
                    userId='me',
                    id=msg['id'],
                    format='metadata',
                    metadataHeaders=['From', 'Subject', 'Date']
                ).execute()
                
                headers = message['payload'].get('headers', [])
                subject = next((h['value'] for h in headers if h['name'] == 'Subject'), 'No Subject')
                sender = next((h['value'] for h in headers if h['name'] == 'From'), 'Unknown Sender')
                
                # Clean up sender name
                if '<' in sender:
                    sender = sender.split('<')[0].strip()
                
                # Truncate long subjects
                if len(subject) > 50:
                    subject = subject[:47] + "..."
                
                email_summaries.append(f"• **{sender}:** {subject}")
                
            except Exception as e:
                print(f"❌ Error reading email {msg['id']}: {e}")
                continue
        
        if email_summaries:
            header = f"📧 **Priority Emails:** {len(email_summaries)} unread today"
            return header + "\n\n" + "\n".join(email_summaries)
        else:
            return "📧 **Priority Emails:** No unread emails today"
            
    except Exception as e:
        print(f"❌ Gmail error: {e}")
        return "📧 **Priority Emails:** Error retrieving email data"

def get_email_metrics():
    """Get email metrics for briefing context"""
    if not gmail_service:
        return "📊 **Email Metrics:** Gmail integration not available"
    
    try:
        # Get inbox info
        profile = gmail_service.users().getProfile(userId='me').execute()
        total_messages = profile.get('messagesTotal', 0)
        
        # Get unread count
        unread_result = gmail_service.users().messages().list(
            userId='me',
            q='is:unread',
            maxResults=1
        ).execute()
        unread_count = unread_result.get('resultSizeEstimate', 0)
        
        return f"📊 **Email Status:** {unread_count} unread of {total_messages} total messages"
        
    except Exception as e:
        print(f"❌ Email metrics error: {e}")
        return "📊 **Email Status:** Error retrieving email metrics"

# ============================================================================
# WORK CALENDAR FUNCTIONS (Vivian's Specialty)
# ============================================================================

def get_work_calendar_events(start_time, end_time, max_results=100):
    """Get work calendar events with enhanced error handling"""
    if not calendar_service or not accessible_calendars:
        return []
    
    try:
        # Use the work calendar ID from accessible_calendars
        calendar_name, calendar_id = accessible_calendars[0]  # Only one work calendar
        
        events_result = calendar_service.events().list(
            calendarId=calendar_id,
            timeMin=start_time.isoformat(),
            timeMax=end_time.isoformat(),
            maxResults=max_results,
            singleEvents=True,
            orderBy='startTime'
        ).execute()
        
        events = events_result.get('items', [])
        return events
        
    except Exception as e:
        print(f"❌ Error getting work events: {e}")
        return []

def format_work_event(event, user_timezone=None):
    """Format a work calendar event with PR context"""
    if user_timezone is None:
        user_timezone = pytz.timezone('America/Toronto')
    
    start = event['start'].get('dateTime', event['start'].get('date'))
    title = event.get('summary', 'Untitled Meeting')
    location = event.get('location', '')
    description = event.get('description', '')
    
    # Add work context with PR intelligence
    if any(keyword in title.lower() for keyword in ['meeting', 'call', 'sync', 'standup', 'review']):
        title = f"💼 {title}"
    elif any(keyword in title.lower() for keyword in ['interview', 'media', 'press', 'pr']):
        title = f"📺 {title}"
    elif any(keyword in title.lower() for keyword in ['presentation', 'demo', 'launch']):
        title = f"🎯 {title}"
    else:
        title = f"📅 {title}"
    
    if 'T' in start:  # Has time
        try:
            utc_time = datetime.fromisoformat(start.replace('Z', '+00:00'))
            local_time = utc_time.astimezone(user_timezone)
            time_str = local_time.strftime('%I:%M %p')
            
            location_str = f" ({location})" if location else ""
            return f"• {time_str}: {title}{location_str}"
        except Exception as e:
            print(f"❌ Error formatting work event: {e}")
            return f"• {title}"
    else:  # All day event
        location_str = f" ({location})" if location else ""
        return f"• All Day: {title}{location_str}"

def get_work_schedule_today():
    """Get today's work schedule"""
    if not calendar_service or not accessible_calendars:
        return f"📅 **Today's Work Schedule:** {CALENDAR_UNAVAILABLE_MSG}"
    
    try:
        toronto_tz = pytz.timezone('America/Toronto')
        
        today_toronto = datetime.now(toronto_tz).replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow_toronto = today_toronto.replace(hour=23, minute=59, second=59)
        
        today_utc = today_toronto.astimezone(pytz.UTC)
        tomorrow_utc = tomorrow_toronto.astimezone(pytz.UTC)
        
        # Get events from work calendar only
        events = get_work_calendar_events(today_utc, tomorrow_utc)
        
        if not events:
            return "💼 **Today's Work Schedule:** No work meetings scheduled"
        
        # Format events
        formatted_events = []
        for event in events:
            formatted = format_work_event(event, toronto_tz)
            formatted_events.append(formatted)
        
        # Sort by time
        def get_event_time(event):
            start = event['start'].get('dateTime', event['start'].get('date'))
            try:
                if 'T' in start:
                    utc_time = datetime.fromisoformat(start.replace('Z', '+00:00'))
                    return utc_time.astimezone(toronto_tz)
                else:
                    return datetime.fromisoformat(start)
            except:
                return datetime.now(toronto_tz)
        
        events.sort(key=get_event_time)
        formatted_events = [format_work_event(event, toronto_tz) for event in events]
        
        header = f"💼 **Today's Work Schedule:** {len(events)} meetings/events"
        
        return header + "\n\n" + "\n".join(formatted_events[:15])
        
    except Exception as e:
        print(f"❌ Work calendar error: {e}")
        return "💼 **Today's Work Schedule:** Error retrieving work calendar data"

def get_work_upcoming_events(days=7):
    """Get upcoming work events"""
    if not calendar_service or not accessible_calendars:
        return f"💼 **Upcoming Work Events ({days} days):** {CALENDAR_UNAVAILABLE_MSG}"
    
    try:
        toronto_tz = pytz.timezone('America/Toronto')
        
        start_toronto = datetime.now(toronto_tz)
        end_toronto = start_toronto + timedelta(days=days)
        
        start_utc = start_toronto.astimezone(pytz.UTC)
        end_utc = end_toronto.astimezone(pytz.UTC)
        
        # Get events from work calendar only
        events = get_work_calendar_events(start_utc, end_utc)
        
        if not events:
            return f"📅 **Upcoming Work Events ({days} days):** No work meetings scheduled\n\n💼 **PR Strategy:** Clear calendar for strategic planning and stakeholder engagement"
        
        events_by_date = defaultdict(list)
        
        for event in events:
            start = event['start'].get('dateTime', event['start'].get('date'))
            
            try:
                if 'T' in start:
                    utc_time = datetime.fromisoformat(start.replace('Z', '+00:00'))
                    toronto_time = utc_time.astimezone(toronto_tz)
                    date_str = toronto_time.strftime('%a %m/%d')
                    formatted = format_work_event(event, toronto_tz)
                    events_by_date[date_str].append(formatted)
                else:
                    date_obj = datetime.fromisoformat(start)
                    date_str = date_obj.strftime('%a %m/%d')
                    formatted = format_work_event(event, toronto_tz)
                    events_by_date[date_str].append(formatted)
            except Exception as e:
                print(f"❌ Date parsing error: {e}")
                continue
        
        formatted = []
        total_events = len(events)
        
        for date, day_events in list(events_by_date.items())[:7]:
            formatted.append(f"**{date}**")
            formatted.extend(day_events[:6])
        
        header = f"📅 **Upcoming Work Events ({days} days):** {total_events} total"
        
        return header + "\n\n" + "\n".join(formatted)
        
    except Exception as e:
        print(f"❌ Work calendar error: {e}")
        return f"📅 **Upcoming Work Events ({days} days):** Error retrieving work calendar data"

def get_work_morning_briefing():
    """Work-focused morning briefing with PR intelligence - includes weekend mode"""
    toronto_tz = pytz.timezone('America/Toronto')
    current_day = datetime.now(toronto_tz).weekday()
    is_weekend = current_day >= 5  # Saturday=5, Sunday=6
    current_time = datetime.now(toronto_tz).strftime('%A, %B %d')
    
    # Weekend mode - focus on personal time instead of work
    if is_weekend:
        if not calendar_service or not accessible_calendars:
            return f"📺 **Vivian's Weekend Brief - {current_time}**\n\n✨ **Weekend Mode:** Work coordination paused for personal time\n\n📅 **Personal Calendar:** Calendar integration not available\n\n💡 **Weekend Wisdom:** This is your time for rest, creativity, and personal fulfillment. Work coordination resumes Monday!"
        
        try:
            # Get any weekend events (might be personal)
            today_toronto = datetime.now(toronto_tz).replace(hour=0, minute=0, second=0, microsecond=0)
            tomorrow_toronto = today_toronto.replace(hour=23, minute=59, second=59)
            
            today_utc = today_toronto.astimezone(pytz.UTC)
            tomorrow_utc = tomorrow_toronto.astimezone(pytz.UTC)
            
            weekend_events = get_work_calendar_events(today_utc, tomorrow_utc)
            
            weekend_schedule = ""
            if weekend_events:
                formatted_events = []
                for event in weekend_events[:3]:
                    # Format without work context for weekends
                    title = event.get('summary', 'Untitled Event')
                    start = event['start'].get('dateTime', event['start'].get('date'))
                    
                    if 'T' in start:
                        utc_time = datetime.fromisoformat(start.replace('Z', '+00:00'))
                        local_time = utc_time.astimezone(toronto_tz)
                        time_str = local_time.strftime('%I:%M %p')
                        formatted_events.append(f"• {time_str}: 🌿 {title}")
                    else:
                        formatted_events.append(f"• All Day: 🌿 {title}")
                
                weekend_schedule = "📅 **Today's Personal Schedule:**\n" + "\n".join(formatted_events)
            else:
                weekend_schedule = "📅 **Today's Personal Schedule:** No events scheduled - perfect for relaxation!"
            
            briefing = f"📺 **Vivian's Weekend Coordination - {current_time}**\n\n"
            briefing += "Good morning! Weekend personal coordination and leisure planning:\n\n"
            briefing += f"{weekend_schedule}\n\n"
            briefing += "✨ **Weekend Priorities:**\n"
            briefing += "• Rest and recharge for the week ahead\n"
            briefing += "• Personal projects and creative pursuits\n" 
            briefing += "• Quality time with family and friends\n"
            briefing += "• Self-care and wellness activities\n\n"
            briefing += "💡 **Weekend Wisdom:** This is your time for rest, creativity, and personal fulfillment. Work coordination resumes Monday!"
            
            return briefing
            
        except Exception as e:
            print(f"❌ Weekend briefing error: {e}")
            return f"📺 **Vivian's Weekend Brief - {current_time}**\n\n✨ **Weekend Mode:** Work coordination paused for personal time\n\n❌ **Error:** Unable to load personal schedule\n\n💡 **Weekend Wisdom:** This is your time for rest, creativity, and personal fulfillment. Work coordination resumes Monday!"
    
    # Weekday mode - regular work focus
    if not calendar_service or not accessible_calendars:
        return f"🌅 **Work Morning Briefing:** {CALENDAR_UNAVAILABLE_MSG}"
    
    try:
        today_schedule = get_work_schedule_today()
        
        # Get tomorrow's work events
        today_toronto = datetime.now(toronto_tz).replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow_toronto = today_toronto + timedelta(days=1)
        day_after_toronto = tomorrow_toronto + timedelta(days=1)
        
        tomorrow_utc = tomorrow_toronto.astimezone(pytz.UTC)
        day_after_utc = day_after_toronto.astimezone(pytz.UTC)
        
        # Get tomorrow's work events from work calendar only
        tomorrow_events = get_work_calendar_events(tomorrow_utc, day_after_utc)
        
        if tomorrow_events:
            tomorrow_formatted = []
            for event in tomorrow_events[:4]:
                formatted = format_work_event(event, toronto_tz)
                tomorrow_formatted.append(formatted)
            tomorrow_preview = "💼 **Tomorrow's Work Preview:**\n" + "\n".join(tomorrow_formatted)
        else:
            tomorrow_preview = "💼 **Tomorrow's Work Preview:** Clear schedule"
        
        # Get email context for briefing
        email_metrics = get_email_metrics()
        priority_emails = get_priority_emails(3)

        # Routines / recurring tasks due today (from the Tasks sheet)
        tasks_due = get_tasks_due_today()

        briefing = f"🌅 **Good Morning! Work Briefing for {current_time}**\n\n{today_schedule}\n\n{tasks_due}\n\n{tomorrow_preview}\n\n{email_metrics}\n\n{priority_emails}"
        
        return briefing
        
    except Exception as e:
        print(f"❌ Work morning briefing error: {e}")
        return "🌅 **Work Morning Briefing:** Error generating briefing"

def export_work_data_for_rose():
    """Export work calendar data for Rose's executive briefings"""
    if not calendar_service or not accessible_calendars:
        return {
            'status': 'unavailable',
            'message': CALENDAR_UNAVAILABLE_MSG,
            'work_events': [],
            'pr_insights': []
        }
    
    try:
        toronto_tz = pytz.timezone('America/Toronto')
        now = datetime.now(toronto_tz)
        
        # Get next 7 days of work events for Rose
        end_time = now + timedelta(days=7)
        
        # Get events from work calendar only
        events = get_work_calendar_events(now, end_time)
        
        formatted_events = []
        pr_insights = []
        
        for event in events:
            start = event['start'].get('dateTime', event['start'].get('date'))
            title = event.get('summary', 'Untitled Meeting')
            location = event.get('location', '')
            description = event.get('description', '')
            
            # Format for Rose consumption
            if 'T' in start:
                utc_time = datetime.fromisoformat(start.replace('Z', '+00:00'))
                toronto_time = utc_time.astimezone(toronto_tz)
                date_str = toronto_time.strftime('%A, %B %d')
                time_str = toronto_time.strftime('%I:%M %p')
                
                formatted_events.append({
                    'date': date_str,
                    'time': time_str,
                    'title': title,
                    'location': location,
                    'type': 'work_meeting',
                    'calendar': '💼 Work Calendar'
                })
                
                # Generate PR insights
                if any(keyword in title.lower() for keyword in ['interview', 'media', 'press', 'pr']):
                    pr_insights.append({
                        'date': date_str,
                        'time': time_str,
                        'insight': f"Media/PR event: {title}",
                        'preparation': 'Prepare talking points, media kit, and follow-up materials'
                    })
                elif any(keyword in title.lower() for keyword in ['presentation', 'demo', 'launch']):
                    pr_insights.append({
                        'date': date_str,
                        'time': time_str,
                        'insight': f"High-visibility event: {title}",
                        'preparation': 'Coordinate communications strategy and stakeholder updates'
                    })
        
        return {
            'status': 'success',
            'message': f'Work calendar data for next 7 days ({len(formatted_events)} events)',
            'work_events': formatted_events,
            'pr_insights': pr_insights,
            'calendar_source': 'Vivian Spencer - PR & Communications',
            'exported_at': now.isoformat()
        }
        
    except Exception as e:
        print(f"❌ Error exporting work data for Rose: {e}")
        return {
            'status': 'error',
            'message': f'Error exporting work data: {str(e)}',
            'work_events': [],
            'pr_insights': []
        }

# ============================================================================
# RECURRING TASKS & ONE-OFF EVENTS
# ----------------------------------------------------------------------------
# Two complementary stores, both living in services Vivian already uses:
#   1. Google Calendar  -> one-off and recurring *timed* events (RRULE).
#   2. Google Sheets     -> recurring routines / habits and to-dos you check
#                           off. A "Tasks" tab with simple, human-editable
#                           columns; Vivian computes what is due each day.
# Nothing is stored locally, so everything survives container restarts.
# ============================================================================

TASKS_SHEET_NAME = os.getenv('VIVIAN_TASKS_SHEET_NAME', 'Tasks')

# Column order expected on the Tasks tab (row 1 is a header row):
#   A: Task        - description, e.g. "Morning vitamins"
#   B: Type        - "recurring" or "oneoff"
#   C: Frequency   - recurring: daily | weekdays | weekends |
#                                weekly:Mon,Wed | monthly:15 | monthly:last
#                    oneoff:    (leave blank, uses Date)
#   D: Time        - optional, e.g. "7:00 AM" (display only)
#   E: Date        - YYYY-MM-DD. oneoff = due date; recurring = anchor/start
#   F: Last Done   - YYYY-MM-DD, managed by Vivian
#   G: Status      - active | done | paused (default active)
#   H: Notes       - optional free text
TASKS_HEADER = ['Task', 'Type', 'Frequency', 'Time', 'Date', 'Last Done', 'Status', 'Notes']

_WEEKDAY_ABBR = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
# Map flexible day spellings -> Python weekday() index and -> RRULE BYDAY code
_DAY_TO_IDX = {
    'mon': 0, 'monday': 0, 'tue': 1, 'tues': 1, 'tuesday': 1,
    'wed': 2, 'weds': 2, 'wednesday': 2, 'thu': 3, 'thur': 3, 'thurs': 3, 'thursday': 3,
    'fri': 4, 'friday': 4, 'sat': 5, 'saturday': 5, 'sun': 6, 'sunday': 6,
}
_IDX_TO_BYDAY = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


def get_sheets_service():
    """Build a Google Sheets service reusing the calendar/Gmail OAuth credentials."""
    if not calendar_service:
        return None
    try:
        oauth_credentials = calendar_service._http.credentials
        return build('sheets', 'v4', credentials=oauth_credentials)
    except Exception as e:
        print(f"❌ Could not build Sheets service: {e}")
        return None


def _get_tasks_spreadsheet_id():
    return os.getenv('VIVIAN_DRIVE_FILE_ID', '1s42vLc5n3VildpkdVdBMyMNFPzBcXqggqlB4E758Nq4')


def _parse_date(value):
    """Parse a YYYY-MM-DD string into a date, tolerating blanks/whitespace."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except (ValueError, AttributeError):
        return None


def _is_last_day_of_month(d):
    return (d + timedelta(days=1)).day == 1


def task_due_today(task, today=None):
    """Decide whether a single task row is due today.

    `task` is a dict with keys matching TASKS_HEADER (lowercased, spaces->_).
    Returns True/False. Anything already done today or paused is not due.
    """
    if today is None:
        today = datetime.now(pytz.timezone('America/Toronto')).date()

    status = (task.get('status') or 'active').strip().lower()
    if status in ('paused', 'done'):
        # A one-off explicitly marked done stays done; recurring tasks use
        # Last Done (below) rather than Status to reset each day.
        if status == 'paused':
            return False
        if (task.get('type') or '').strip().lower() == 'oneoff':
            return False

    # Already completed today?
    if _parse_date(task.get('last_done')) == today:
        return False

    task_type = (task.get('type') or 'recurring').strip().lower()

    if task_type == 'oneoff':
        return _parse_date(task.get('date')) == today

    # Recurring: do not surface before its start/anchor date.
    start = _parse_date(task.get('date'))
    if start and today < start:
        return False

    return frequency_matches(task.get('frequency'), today)


def frequency_matches(frequency, day):
    """Return True if a recurring frequency spec fires on `day` (a date)."""
    if not frequency:
        return False
    spec = frequency.strip().lower()

    if spec == 'daily':
        return True
    if spec == 'weekdays':
        return day.weekday() < 5
    if spec == 'weekends':
        return day.weekday() >= 5

    if spec.startswith('weekly'):
        # weekly:Mon,Wed  (no day list => every week on the anchor's weekday is
        # ambiguous, so treat bare "weekly" as matching today's weekday only when
        # a day list is supplied; otherwise require an explicit day).
        _, _, days = spec.partition(':')
        wanted = {_DAY_TO_IDX[d.strip()] for d in days.split(',') if d.strip() in _DAY_TO_IDX}
        return day.weekday() in wanted

    if spec.startswith('monthly'):
        _, _, which = spec.partition(':')
        which = which.strip()
        if which == 'last':
            return _is_last_day_of_month(day)
        if which.isdigit():
            return day.day == int(which)
        # bare "monthly" => first of month
        return day.day == 1

    return False


def read_tasks():
    """Read the Tasks tab and return a list of normalized task dicts.

    Each dict carries a `_row` index (1-based sheet row) so writes can target it.
    Returns (tasks, error_message). On success error_message is None.
    """
    sheets_service = get_sheets_service()
    if not sheets_service:
        return [], "Sheets service unavailable (calendar/OAuth not initialized)"

    try:
        result = sheets_service.spreadsheets().values().get(
            spreadsheetId=_get_tasks_spreadsheet_id(),
            range=f'{TASKS_SHEET_NAME}!A:H'
        ).execute()
    except HttpError as e:
        if 'Unable to parse range' in str(e):
            return [], (f"No '{TASKS_SHEET_NAME}' tab found. Create a tab named "
                        f"'{TASKS_SHEET_NAME}' with columns: {', '.join(TASKS_HEADER)}")
        return [], f"Could not read Tasks tab: {e}"
    except Exception as e:
        return [], f"Could not read Tasks tab: {e}"

    rows = result.get('values', [])
    if not rows:
        return [], None

    # Skip the header row if present (first cell looks like our header).
    start_idx = 0
    if rows and rows[0] and rows[0][0].strip().lower() in ('task', 'tasks'):
        start_idx = 1

    keys = ['task', 'type', 'frequency', 'time', 'date', 'last_done', 'status', 'notes']
    tasks = []
    for offset, row in enumerate(rows[start_idx:]):
        if not row or not (row[0] if row else '').strip():
            continue
        padded = (row + [''] * len(keys))[:len(keys)]
        task = {k: (v.strip() if isinstance(v, str) else v) for k, v in zip(keys, padded)}
        task['_row'] = start_idx + offset + 1  # 1-based row number in the sheet
        tasks.append(task)

    return tasks, None


def get_tasks_due_today(today=None):
    """Format the routines/to-dos due today for a briefing or command."""
    tasks, error = read_tasks()
    if error:
        return f"✅ **Today's Routines & Tasks:** {error}"
    if not tasks:
        return "✅ **Today's Routines & Tasks:** No tasks defined yet"

    if today is None:
        today = datetime.now(pytz.timezone('America/Toronto')).date()

    due = [t for t in tasks if task_due_today(t, today)]
    if not due:
        return "✅ **Today's Routines & Tasks:** All clear — nothing due 🎉"

    # Sort: timed items first (by time), then untimed, alphabetical.
    def sort_key(t):
        return (0 if t.get('time') else 1, t.get('time', ''), t.get('task', '').lower())

    lines = []
    for t in sorted(due, key=sort_key):
        time_str = f"{t['time']} — " if t.get('time') else ""
        tag = "🔁" if (t.get('type') or 'recurring').lower() != 'oneoff' else "📌"
        lines.append(f"• {tag} {time_str}{t['task']}")

    return f"✅ **Today's Routines & Tasks:** {len(due)} due\n\n" + "\n".join(lines[:20])


def add_task(task, task_type='recurring', frequency='', time='', date='', notes=''):
    """Append a new task/routine row to the Tasks tab."""
    sheets_service = get_sheets_service()
    if not sheets_service:
        return "❌ Cannot add task: Sheets service unavailable"

    task_type = (task_type or 'recurring').strip().lower()
    if task_type not in ('recurring', 'oneoff'):
        task_type = 'recurring'

    # A one-off with no date defaults to today; a recurring with no date leaves
    # the anchor blank (fires whenever its frequency matches).
    toronto_today = datetime.now(pytz.timezone('America/Toronto')).date().isoformat()
    if task_type == 'oneoff' and not date:
        date = toronto_today

    row = [task, task_type, frequency, time, date, '', 'active', notes]
    try:
        sheets_service.spreadsheets().values().append(
            spreadsheetId=_get_tasks_spreadsheet_id(),
            range=f'{TASKS_SHEET_NAME}!A:H',
            valueInputOption='USER_ENTERED',
            insertDataOption='INSERT_ROWS',
            body={'values': [row]}
        ).execute()
    except HttpError as e:
        if e.resp.status == 403:
            return ("❌ Cannot add task: the OAuth token lacks Sheets write access. "
                    "Re-authorize GMAIL_TOKEN_JSON with the full spreadsheets scope.")
        if 'Unable to parse range' in str(e):
            return (f"❌ No '{TASKS_SHEET_NAME}' tab found. Create a tab named "
                    f"'{TASKS_SHEET_NAME}' with columns: {', '.join(TASKS_HEADER)}")
        return f"❌ Could not add task: {e}"
    except Exception as e:
        return f"❌ Could not add task: {e}"

    detail = f"{task_type}"
    if frequency:
        detail += f", {frequency}"
    if time:
        detail += f", {time}"
    if date:
        detail += f", {date}"
    return f"✅ Added task: **{task}** ({detail})"


def complete_task(task_name):
    """Mark a task done: stamp Last Done = today (and Status=done for one-offs)."""
    sheets_service = get_sheets_service()
    if not sheets_service:
        return "❌ Cannot update task: Sheets service unavailable"

    tasks, error = read_tasks()
    if error:
        return f"❌ {error}"

    name = (task_name or '').strip().lower()
    matches = [t for t in tasks if t['task'].strip().lower() == name]
    if not matches:
        # Fall back to a partial match for convenience.
        matches = [t for t in tasks if name and name in t['task'].strip().lower()]
    if not matches:
        return f"❌ No task matching “{task_name}” found"
    if len(matches) > 1:
        names = ", ".join(f"“{t['task']}”" for t in matches[:5])
        return f"❓ Multiple tasks match “{task_name}”: {names}. Be more specific."

    target = matches[0]
    today = datetime.now(pytz.timezone('America/Toronto')).date().isoformat()
    new_status = 'done' if (target.get('type') or '').lower() == 'oneoff' else (target.get('status') or 'active')

    try:
        sheets_service.spreadsheets().values().update(
            spreadsheetId=_get_tasks_spreadsheet_id(),
            range=f"{TASKS_SHEET_NAME}!F{target['_row']}:G{target['_row']}",
            valueInputOption='USER_ENTERED',
            body={'values': [[today, new_status]]}
        ).execute()
    except HttpError as e:
        if e.resp.status == 403:
            return ("❌ Cannot update task: the OAuth token lacks Sheets write access. "
                    "Re-authorize GMAIL_TOKEN_JSON with the full spreadsheets scope.")
        return f"❌ Could not update task: {e}"
    except Exception as e:
        return f"❌ Could not update task: {e}"

    return f"✅ Marked done: **{target['task']}** ({today})"


def build_recurrence_rule(recurrence):
    """Translate a simple recurrence spec into a Google Calendar RRULE list.

    Accepts: daily | weekdays | weekends | weekly | weekly:Mon,Wed |
             monthly | monthly:15 | yearly. Returns [] for one-off/none.
    """
    if not recurrence:
        return []
    spec = recurrence.strip().lower()

    if spec == 'daily':
        return ['RRULE:FREQ=DAILY']
    if spec == 'weekdays':
        return ['RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR']
    if spec == 'weekends':
        return ['RRULE:FREQ=WEEKLY;BYDAY=SA,SU']
    if spec.startswith('weekly'):
        _, _, days = spec.partition(':')
        byday = [_IDX_TO_BYDAY[_DAY_TO_IDX[d.strip()]] for d in days.split(',') if d.strip() in _DAY_TO_IDX]
        if byday:
            return [f"RRULE:FREQ=WEEKLY;BYDAY={','.join(byday)}"]
        return ['RRULE:FREQ=WEEKLY']
    if spec.startswith('monthly'):
        _, _, which = spec.partition(':')
        which = which.strip()
        if which.isdigit():
            return [f"RRULE:FREQ=MONTHLY;BYMONTHDAY={int(which)}"]
        return ['RRULE:FREQ=MONTHLY']
    if spec == 'yearly':
        return ['RRULE:FREQ=YEARLY']
    return []


def create_calendar_event(summary, date=None, time=None, duration_minutes=60,
                          recurrence=None, description=None, location=None):
    """Create a one-off or recurring event on the work calendar.

    date: YYYY-MM-DD (defaults to today). time: "HH:MM" 24h or "7:00 AM".
    No time => all-day event. recurrence => see build_recurrence_rule.
    """
    if not calendar_service or not accessible_calendars:
        return f"📅 **Event not created:** {CALENDAR_UNAVAILABLE_MSG}"

    toronto_tz = pytz.timezone('America/Toronto')

    event_date = _parse_date(date) or datetime.now(toronto_tz).date()

    event_body = {'summary': summary}
    if description:
        event_body['description'] = description
    if location:
        event_body['location'] = location

    if time:
        parsed_time = None
        for fmt in ('%H:%M', '%I:%M %p', '%I%p', '%I %p'):
            try:
                parsed_time = datetime.strptime(time.strip(), fmt).time()
                break
            except ValueError:
                continue
        if parsed_time is None:
            return f"❌ Could not understand the time “{time}”. Try “9:00 AM” or “14:30”."

        start_dt = toronto_tz.localize(datetime.combine(event_date, parsed_time))
        end_dt = start_dt + timedelta(minutes=int(duration_minutes or 60))
        event_body['start'] = {'dateTime': start_dt.isoformat(), 'timeZone': 'America/Toronto'}
        event_body['end'] = {'dateTime': end_dt.isoformat(), 'timeZone': 'America/Toronto'}
    else:
        # All-day event (end date is exclusive in the Calendar API).
        event_body['start'] = {'date': event_date.isoformat()}
        event_body['end'] = {'date': (event_date + timedelta(days=1)).isoformat()}

    rrule = build_recurrence_rule(recurrence)
    if rrule:
        event_body['recurrence'] = rrule

    try:
        _, calendar_id = accessible_calendars[0]
        created = calendar_service.events().insert(
            calendarId=calendar_id,
            body=event_body
        ).execute()
    except HttpError as e:
        if e.resp.status == 403:
            return ("❌ Cannot create event: the OAuth token lacks Calendar write access. "
                    "Re-authorize GMAIL_TOKEN_JSON with the full calendar scope.")
        return f"❌ Could not create event: {e}"
    except Exception as e:
        return f"❌ Could not create event: {e}"

    when = event_date.strftime('%a %b %d')
    if time:
        when += f" at {time}"
    recur_note = f" (repeats: {recurrence})" if rrule else ""
    link = created.get('htmlLink', '')
    msg = f"✅ Created event: **{summary}** — {when}{recur_note}"
    if link:
        msg += f"\n🔗 {link}"
    return msg


# ============================================================================
# PR & COMMUNICATIONS RESEARCH FUNCTIONS
# ============================================================================

async def pr_research_enhanced(query, focus_area="pr", num_results=3):
    """Enhanced PR and communications research with comprehensive error handling"""
    if not BRAVE_API_KEY:
        return "🔍 PR research requires Brave Search API configuration", []
    
    try:
        pr_query = f"{query} {focus_area} communications PR strategy media relations 2025"
        
        headers = {
            'X-Subscription-Token': BRAVE_API_KEY,
            'Accept': 'application/json'
        }
        
        params = {
            'q': pr_query,
            'count': num_results,
            'country': 'US',
            'search_lang': 'en',
            'ui_lang': 'en',
            'safesearch': 'moderate'
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get('https://api.search.brave.com/res/v1/web/search', 
                                   headers=headers, params=params, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()
                    results = data.get('web', {}).get('results', [])
                    
                    if not results:
                        return "🔍 No PR research results found for this query", []
                    
                    formatted_results = []
                    sources = []
                    
                    for i, result in enumerate(results[:num_results]):
                        title = result.get('title', 'No title')
                        snippet = result.get('description', 'No description')
                        url = result.get('url', '')
                        
                        domain = url.split('/')[2] if len(url.split('/')) > 2 else 'Unknown'
                        
                        formatted_results.append(f"**{i+1}. {title}**\n{snippet}")
                        sources.append({
                            'number': i+1,
                            'title': title,
                            'url': url,
                            'domain': domain
                        })
                    
                    return "\n\n".join(formatted_results), sources
                else:
                    return f"🔍 PR search error: HTTP {response.status}", []
                    
    except asyncio.TimeoutError:
        return "🔍 PR search timed out", []
    except Exception as e:
        print(f"❌ PR search error: {e}")
        return f"🔍 PR search error: Please try again", []

async def news_monitoring_search(query, num_results=5):
    """News monitoring for PR awareness"""
    if not BRAVE_API_KEY:
        return "📰 News monitoring requires Brave Search API configuration", []
    
    try:
        news_query = f"{query} news recent 2025"
        
        headers = {
            'X-Subscription-Token': BRAVE_API_KEY,
            'Accept': 'application/json'
        }
        
        params = {
            'q': news_query,
            'count': num_results,
            'country': 'US',
            'search_lang': 'en',
            'ui_lang': 'en',
            'safesearch': 'moderate',
            'freshness': 'pd'  # Past day for fresh news
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get('https://api.search.brave.com/res/v1/web/search', 
                                   headers=headers, params=params, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()
                    results = data.get('web', {}).get('results', [])
                    
                    if not results:
                        return "📰 No recent news found for this query", []
                    
                    formatted_results = []
                    sources = []
                    
                    for i, result in enumerate(results[:num_results]):
                        title = result.get('title', 'No title')
                        snippet = result.get('description', 'No description')
                        url = result.get('url', '')
                        
                        domain = url.split('/')[2] if len(url.split('/')) > 2 else 'Unknown'
                        
                        formatted_results.append(f"**{i+1}. {title}**\n{snippet}")
                        sources.append({
                            'number': i+1,
                            'title': title,
                            'url': url,
                            'domain': domain
                        })
                    
                    return "\n\n".join(formatted_results), sources
                else:
                    return f"📰 News search error: HTTP {response.status}", []
                    
    except asyncio.TimeoutError:
        return "📰 News search timed out", []
    except Exception as e:
        print(f"❌ News search error: {e}")
        return f"📰 News search error: Please try again", []

# ============================================================================
# ENHANCED FUNCTION HANDLING
# ============================================================================

async def handle_vivian_functions_enhanced(run, thread_id):
    """Enhanced function handling with work calendar and PR functions"""
    
    if not run or not hasattr(run, 'required_action') or not run.required_action:
        return
        
    if not hasattr(run.required_action, 'submit_tool_outputs') or not run.required_action.submit_tool_outputs:
        return
    
    if not hasattr(run.required_action.submit_tool_outputs, 'tool_calls') or not run.required_action.submit_tool_outputs.tool_calls:
        return
    
    tool_outputs = []
    
    for tool_call in run.required_action.submit_tool_outputs.tool_calls:
        function_name = getattr(tool_call.function, 'name', 'unknown')
        
        try:
            arguments_str = getattr(tool_call.function, 'arguments', '{}')
            arguments = json.loads(arguments_str) if arguments_str else {}
        except (json.JSONDecodeError, AttributeError) as e:
            print(f"❌ Error parsing function arguments: {e}")
            arguments = {}
        
        print(f"💼 Vivian Function: {function_name}")
        print(f"📋 Arguments: {arguments}")
        
        try:
            # WORK CALENDAR FUNCTIONS
            if function_name == "get_work_schedule_today":
                output = get_work_schedule_today()
                
            elif function_name == "get_work_upcoming_events":
                days = arguments.get('days', 7)
                output = get_work_upcoming_events(days)
                
            elif function_name == "get_work_morning_briefing":
                output = get_work_morning_briefing()
            
            elif function_name == "read_briefing_notes":
                output = read_briefing_notes()
            
            elif function_name == "generate_work_briefing":
                briefing_type = arguments.get('type', 'morning')
                # For OpenAI Assistant, return text format not embeds
                briefing_notes = read_briefing_notes()
                calendar_summary = get_work_calendar_summary()
                output = f"**Work Briefing ({briefing_type.title()})**\n\n{briefing_notes}\n\n---\n\n{calendar_summary}"
            
            elif function_name == "generate_work_review":
                # For OpenAI Assistant, return text format not embeds
                briefing_notes = read_briefing_notes()
                calendar_summary = get_work_calendar_summary()
                output = f"**End-of-Day Work Review**\n\n{briefing_notes}\n\n---\n\n{calendar_summary}"
            
            elif function_name == "get_work_calendar_summary":
                output = get_work_calendar_summary()
                
            elif function_name == "export_work_data_for_rose":
                export_data = export_work_data_for_rose()
                if export_data['status'] == 'success':
                    output = f"📊 **Work Data Export:** {export_data['message']}\n\n"
                    if export_data['work_events']:
                        output += "**Sample Work Events:**\n"
                        for event in export_data['work_events'][:3]:
                            output += f"• {event['date']} at {event['time']}: {event['title']}\n"
                    if export_data['pr_insights']:
                        output += "\n**PR Insights:**\n"
                        for insight in export_data['pr_insights'][:2]:
                            output += f"• {insight['insight']}\n"
                    output += f"\n🤝 **Rose Integration:** Data exported for executive briefing"
                else:
                    output = f"❌ **Export Failed:** {export_data['message']}"
                    
            # EMAIL FUNCTIONS
            elif function_name == "get_priority_emails":
                max_emails = arguments.get('max_emails', 5)
                output = get_priority_emails(max_emails)
                
            elif function_name == "get_email_metrics":
                output = get_email_metrics()
            
            # PR RESEARCH FUNCTIONS
            elif function_name == "pr_research":
                query = arguments.get('query', '')
                focus = arguments.get('focus', 'pr')
                num_results = arguments.get('num_results', 3)
                
                if query:
                    search_results, sources = await pr_research_enhanced(query, focus, num_results)
                    output = f"💼 **PR Research:** {query}\n\n{search_results}"
                    
                    if sources:
                        output += "\n\n📚 **Sources:**\n"
                        for source in sources:
                            output += f"({source['number']}) {source['title']} - {source['domain']}\n"
                else:
                    output = "🔍 No PR research query provided"
                    
            elif function_name == "news_monitoring":
                query = arguments.get('query', '')
                num_results = arguments.get('num_results', 5)
                
                if query:
                    search_results, sources = await news_monitoring_search(query, num_results)
                    output = f"📰 **News Monitoring:** {query}\n\n{search_results}"
                    
                    if sources:
                        output += "\n\n📚 **News Sources:**\n"
                        for source in sources:
                            output += f"({source['number']}) {source['title']} - {source['domain']}\n"
                else:
                    output = "📰 No news monitoring query provided"

            # RECURRING TASKS & ONE-OFF EVENTS
            elif function_name == "create_calendar_event":
                summary = arguments.get('summary') or arguments.get('title', '')
                if summary:
                    output = create_calendar_event(
                        summary=summary,
                        date=arguments.get('date'),
                        time=arguments.get('time'),
                        duration_minutes=arguments.get('duration_minutes', 60),
                        recurrence=arguments.get('recurrence'),
                        description=arguments.get('description'),
                        location=arguments.get('location'),
                    )
                else:
                    output = "❌ No event title provided"

            elif function_name == "get_tasks_due_today":
                output = get_tasks_due_today()

            elif function_name == "add_task":
                task = arguments.get('task') or arguments.get('summary', '')
                if task:
                    output = add_task(
                        task=task,
                        task_type=arguments.get('type', 'recurring'),
                        frequency=arguments.get('frequency', ''),
                        time=arguments.get('time', ''),
                        date=arguments.get('date', ''),
                        notes=arguments.get('notes', ''),
                    )
                else:
                    output = "❌ No task description provided"

            elif function_name == "complete_task":
                task_name = arguments.get('task') or arguments.get('task_name', '')
                if task_name:
                    output = complete_task(task_name)
                else:
                    output = "❌ No task name provided"

            else:
                output = f"❓ Function {function_name} not implemented yet"
                
        except Exception as e:
            print(f"❌ Function execution error: {e}")
            output = f"❌ Error executing {function_name}: {str(e)}"
        
        tool_outputs.append({
            "tool_call_id": tool_call.id,
            "output": output[:1500]  # Keep within reasonable limits
        })
    
    # Submit tool outputs
    try:
        if tool_outputs:
            client.beta.threads.runs.submit_tool_outputs(
                thread_id=thread_id,
                run_id=run.id,
                tool_outputs=tool_outputs
            )
            print(f"✅ Submitted {len(tool_outputs)} tool outputs successfully")
    except Exception as e:
        print(f"❌ Error submitting tool outputs: {e}")

# ============================================================================
# MAIN CONVERSATION HANDLER
# ============================================================================

async def get_vivian_response(message, user_id):
    """Get response from Vivian's enhanced OpenAI assistant"""
    try:
        if not ASSISTANT_ID:
            return "⚠️ Vivian not configured - check VIVIAN_ASSISTANT_ID environment variable"
        
        if user_id in user_conversations and user_conversations[user_id].get('active', False):
            return "💼 Vivian is currently analyzing your PR strategy. Please wait a moment..."
        
        if user_id not in user_conversations:
            thread = client.beta.threads.create()
            user_conversations[user_id] = {'thread_id': thread.id, 'active': False}
            print(f"💼 Created PR thread for user {user_id}")
        
        user_conversations[user_id]['active'] = True
        thread_id = user_conversations[user_id]['thread_id']
        
        clean_message = message.replace(f'<@{bot.user.id}>', '').strip() if hasattr(bot, 'user') and bot.user else message.strip()
        
        # Get current date context for Vivian
        toronto_tz = pytz.timezone('America/Toronto')
        now = datetime.now(toronto_tz)
        today_formatted = now.strftime('%A, %B %d, %Y')
        today_date = now.strftime('%Y-%m-%d')
        tomorrow = now + timedelta(days=1)
        tomorrow_formatted = tomorrow.strftime('%A, %B %d, %Y') 
        tomorrow_date = tomorrow.strftime('%Y-%m-%d')

        enhanced_message = f"""USER PR & COMMUNICATIONS REQUEST: {clean_message}

CURRENT DATE & TIME CONTEXT:
- TODAY: {today_formatted} ({today_date})
- TOMORROW: {tomorrow_formatted} ({tomorrow_date})
- TIMEZONE: America/Toronto

RESPONSE GUIDELINES:
- Use professional PR/communications formatting with strategic headers
- AVAILABLE WORK CALENDARS: {[name for name, _, _ in accessible_calendars]}
- Apply PR specialist tone: strategic, media-savvy, stakeholder-focused
- Keep main content under 1200 characters for Discord efficiency
- Use headers like: 💼 **PR Strategy:** or 📊 **Communications Analysis:**
- When user says "tomorrow" use {tomorrow_date} ({tomorrow_formatted})
- When user says "today" use {today_date} ({today_formatted})
- All times are in Toronto timezone (America/Toronto)
- Focus on work calendar for meeting prep and stakeholder coordination"""
        
        try:
            client.beta.threads.messages.create(
                thread_id=thread_id,
                role="user",
                content=enhanced_message
            )
        except Exception as e:
            if "while a run" in str(e) and "is active" in str(e):
                print("⏳ Waiting for previous PR analysis to complete...")
                await asyncio.sleep(3)
                try:
                    client.beta.threads.messages.create(
                        thread_id=thread_id,
                        role="user",
                        content=enhanced_message
                    )
                except Exception as e2:
                    print(f"❌ Still can't add message: {e2}")
                    return "💼 PR office is busy. Please try again in a moment."
            else:
                print(f"❌ Message creation error: {e}")
                return "❌ Error creating PR message. Please try again."
        
        try:
            run = client.beta.threads.runs.create(
                thread_id=thread_id,
                assistant_id=ASSISTANT_ID,
                instructions="""You are Vivian Spencer, PR & Communications specialist with work calendar integration and Rose coordination.

PR & COMMUNICATIONS APPROACH:
- Use work calendar functions to provide meeting prep and stakeholder coordination
- Apply strategic communications perspective with media intelligence
- Include actionable PR recommendations with timeline coordination

FORMATTING: Use professional PR formatting with strategic headers (💼 📊 📰 🎯 📱) and provide organized, media-savvy guidance.

STRUCTURE:
💼 **PR Strategy:** [strategic overview with work calendar insights]
📊 **Communications Analysis:** [research-backed PR recommendations]
🎯 **Action Items:** [specific next steps with timing and stakeholder focus]

Keep core content focused and always provide strategic context with work calendar coordination. Coordinate with Rose for comprehensive executive assistance."""
            )
        except Exception as e:
            print(f"❌ Run creation error: {e}")
            return "❌ Error starting PR analysis. Please try again."
        
        print(f"💼 Vivian run created: {run.id}")
        
        for attempt in range(20):
            try:
                run_status = client.beta.threads.runs.retrieve(
                    thread_id=thread_id,
                    run_id=run.id
                )
            except Exception as e:
                print(f"❌ Error retrieving run status: {e}")
                await asyncio.sleep(2)
                continue
            
            print(f"🔄 Status: {run_status.status} (attempt {attempt + 1})")
            
            if run_status.status == "completed":
                break
            elif run_status.status == "requires_action":
                await handle_vivian_functions_enhanced(run_status, thread_id)
            elif run_status.status in ["failed", "cancelled", "expired"]:
                print(f"❌ Run {run_status.status}")
                return "❌ PR analysis interrupted. Please try again."
            
            await asyncio.sleep(2)
        else:
            print("⏱️ Run timed out")
            return "⏱️ PR office is busy. Please try again in a moment."
        
        try:
            messages = client.beta.threads.messages.list(thread_id=thread_id, limit=5)
            for msg in messages.data:
                if msg.role == "assistant":
                    response = msg.content[0].text.value
                    return format_for_discord_vivian(response)
        except Exception as e:
            print(f"❌ Error retrieving messages: {e}")
            return "❌ Error retrieving PR guidance. Please try again."
        
        return "💼 PR analysis unclear. Please try again with a different approach."
        
    except Exception as e:
        print(f"❌ Vivian error: {e}")
        print(f"📋 Full traceback: {traceback.format_exc()}")
        return "❌ Something went wrong with PR strategy. Please try again!"
    finally:
        if user_id in user_conversations:
            user_conversations[user_id]['active'] = False

def format_for_discord_vivian(response):
    """Format response for Discord with error handling"""
    try:
        if not response or not isinstance(response, str):
            return "💼 PR strategy processing. Please try again."
        
        response = response.replace('\n\n\n\n', '\n\n')
        response = response.replace('\n\n\n', '\n\n')
        
        if len(response) > 1900:
            response = response[:1900] + "\n\n💼 *(PR insights continue)*"
        
        return response.strip()
        
    except Exception as e:
        print(f"❌ Discord formatting error: {e}")
        return "💼 PR message needs refinement. Please try again."

# ============================================================================
# ENHANCED MESSAGE HANDLING
# ============================================================================

async def send_long_message(original_message, response):
    """Send response with length handling and error recovery"""
    try:
        if len(response) <= 2000:
            await original_message.reply(response)
        else:
            chunks = []
            current_chunk = ""
            
            for line in response.split('\n'):
                if len(current_chunk + line + '\n') > 1900:
                    if current_chunk:
                        chunks.append(current_chunk.strip())
                    current_chunk = line + '\n'
                else:
                    current_chunk += line + '\n'
            
            if current_chunk:
                chunks.append(current_chunk.strip())
            
            for i, chunk in enumerate(chunks):
                if i == 0:
                    await original_message.reply(chunk)
                else:
                    await original_message.channel.send(chunk)
                    
    except discord.HTTPException as e:
        print(f"❌ Discord HTTP error: {e}")
        try:
            await original_message.reply("💼 PR guidance too complex for Discord. Please try a more specific request.")
        except:
            pass
    except Exception as e:
        print(f"❌ Message sending error: {e}")

# ============================================================================
# DISCORD BOT EVENT HANDLERS
# ============================================================================

@bot.event
async def on_ready():
    """Bot startup sequence"""
    print(f"🚀 Starting {ASSISTANT_NAME}...")
    
    # PR Research API test
    if BRAVE_API_KEY:
        print("🔧 PR Research API Configuration Status:")
        print(f" API Key: ✅ Configured")
        print(f" Search Functionality: ✅ PR Research & News Monitoring Ready")
    
    # Initialize Google services (call again in case of startup timing issues)
    initialize_google_services()
    
    # Initialize scheduler for automated briefings
    try:
        # Schedule work briefing at 9:00 AM Toronto time (weekdays only)
        scheduler.add_job(
            send_automated_work_briefing,
            CronTrigger(hour=9, minute=0, timezone=pytz.timezone('America/Toronto')),
            id='daily_work_briefing',
            replace_existing=True
        )
        
        # Schedule work review at 4:30 PM Toronto time (weekdays only)
        scheduler.add_job(
            send_automated_work_review,
            CronTrigger(hour=16, minute=30, timezone=pytz.timezone('America/Toronto')),
            id='daily_work_review',
            replace_existing=True
        )
        
        scheduler.start()
        print("⏰ Automated work briefings scheduled:")
        print("  • Morning: 9:00 AM Toronto time (Mon-Fri)")
        print("  • Review: 4:30 PM Toronto time (Mon-Fri)")
    except Exception as e:
        print(f"⚠️ Failed to start scheduler: {e}")
    
    # Final status
    print(f"📅 Work Calendar Service: {'✅ Ready' if accessible_calendars else '❌ Not available'}")
    print(f"📧 Gmail Service: {'✅ Ready' if gmail_service else '❌ Not available'}")
    print(f"✅ {ASSISTANT_NAME} is online!")
    print(f"🤖 Connected as {bot.user.name}#{bot.user.discriminator} (ID: {bot.user.id})")
    print(f"📅 Work Calendar Status: {'✅ Integrated' if accessible_calendars else '❌ Disabled'}")
    print(f"📧 Gmail Status: {'✅ Integrated' if gmail_service else '❌ Disabled'}")
    print(f"🔍 PR Research: {'✅ Available' if BRAVE_API_KEY else '⚠️ Limited'}")
    print(f"🎯 Allowed Channels: {', '.join(ALLOWED_CHANNELS)}")
    
    await bot.change_presence(
        status=discord.Status.online,
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="💼 PR Strategy & Work Calendar"
        )
    )

def is_rose_vivian_request(message):
    """Detect Rose's specific Vivian request pattern"""
    content = message.content.lower()
    
    # Look for Rose's specific Vivian request pattern
    rose_vivian_patterns = [
        '@vivian spencer' in content and 'work briefing' in content,
        '@vivian spencer' in content and 'pr context' in content,
        '@vivian spencer' in content and 'comprehensive work briefing' in content,
        '@vivian spencer' in content and 'calendar details' in content
    ]
    
    # Check if message is from Rose bot
    is_from_rose = (
        message.author.bot and
        ('rose' in message.author.display_name.lower() or 'Rose Ashcombe' in str(message.author))
    )
    
    detected = any(rose_vivian_patterns) and is_from_rose
    
    if detected:
        print(f"🌹 Rose Vivian request detected from {message.author.display_name}")
        print(f"🌹 Content preview: {content[:100]}...")
    
    return detected

def is_briefing_command(message):
    """Detect briefing commands that Vivian should respond to"""
    content = message.content.lower().strip()
    
    # Check for briefing commands
    briefing_commands = [
        content.startswith('!briefing'),
        content.startswith('!am'),
        content.startswith('!noon'),
        content.startswith('!pm'),
        content.startswith('!quickbriefing'),
        content.startswith('!teambriefing vivian'),
        content.startswith('!teambriefing vivian spencer')
    ]
    
    detected = any(briefing_commands)
    
    if detected:
        print(f"💼 Vivian briefing command detected: {content[:50]}...")
    
    return detected

async def handle_rose_briefing_request(message):
    """Provide Vivian briefing response using static template"""
    try:
        async with message.channel.typing():
            briefing_response = get_vivian_report()
            await send_as_assistant_bot(message.channel, briefing_response, "Vivian Spencer")
            print(f"✨ Vivian provided static briefing response in #{message.channel.name}")
            
    except Exception as e:
        print(f"❌ Error generating Vivian briefing: {e}")
        await send_as_assistant_bot(message.channel, "💼 **Work Briefing:** Currently coordinating priorities. Full report available shortly.", "Vivian Spencer")

async def send_as_assistant_bot(channel, content, assistant_name):
    """Send message with assistant bot formatting (embed)"""
    try:
        embed = discord.Embed(description=content, color=0x1E90FF)  # Dodger blue for Vivian
        await channel.send(embed=embed)
        print(f"✅ Sent {assistant_name} report as embed")
    except Exception as e:
        print(f"❌ Error sending embed: {e}")
        await channel.send(f"**💼 {assistant_name}:**\n{content}")
        print(f"📝 Sent {assistant_name} as simple message")

def get_vivian_report(events=None, brief=False):
    """Generate Vivian's Work & PR briefing with actual calendar integration"""
    if brief:
        # Brief version - just get today's work schedule
        work_today = get_work_schedule_today()
        return f"🐝 **Vivian's Work Brief**\n\n{work_today}"
    
    # Full version - use the comprehensive work morning briefing
    return get_work_morning_briefing()

# ============================================================================
# ENHANCED WORK BRIEFING FUNCTIONS
# ============================================================================

def read_briefing_notes():
    """Read the current briefing notes from Google Sheets or fallback to local file"""
    try:
        # First try to read from Google Sheets if service is available
        if calendar_service:  # Using same credentials as calendar
            try:
                drive_file_id = os.getenv('VIVIAN_DRIVE_FILE_ID', '1s42vLc5n3VildpkdVdBMyMNFPzBcXqggqlB4E758Nq4')
                sheet_gid = os.getenv('VIVIAN_SHEET_GID', '747232342')  # Default to the gid from your URL
                
                if drive_file_id:
                    # Build Google Sheets service using same credentials
                    from googleapiclient.discovery import build
                    oauth_credentials = calendar_service._http.credentials
                    sheets_service = build('sheets', 'v4', credentials=oauth_credentials)
                    
                    # Read the specific sheet (using the gid to determine sheet name or index)
                    # For now, we'll read the first sheet - you can specify sheet name if needed
                    range_name = 'A:Z'  # Read all columns
                    
                    result = sheets_service.spreadsheets().values().get(
                        spreadsheetId=drive_file_id,
                        range=range_name
                    ).execute()
                    
                    values = result.get('values', [])
                    
                    if values:
                        # Convert spreadsheet data to formatted text
                        content = format_spreadsheet_to_briefing(values)
                        print("✅ Briefing notes loaded from Google Sheets")
                        return content
                    else:
                        print("⚠️ Google Sheets is empty")
                        
            except Exception as drive_error:
                print(f"⚠️ Google Sheets read failed: {drive_error}")
                print("🔄 Falling back to local file...")
        
        # Fallback to local file (existing behavior)
        import os
        script_dir = os.path.dirname(os.path.abspath(__file__))
        notes_file = os.path.join(script_dir, "vivian_work_briefings.txt")
        
        if os.path.exists(notes_file):
            with open(notes_file, 'r', encoding='utf-8') as file:
                content = file.read()
            print("✅ Briefing notes loaded from local file")
            return content
        else:
            return "📋 **Briefing Notes:** File not found. Please ensure briefing notes are available."
            
    except Exception as e:
        return f"📋 **Briefing Notes:** Error reading file - {str(e)}"

def format_spreadsheet_to_briefing(values):
    """Convert Google Sheets data to briefing format"""
    try:
        formatted_content = []
        
        for i, row in enumerate(values):
            if not row:  # Skip empty rows
                continue
                
            # If first column has content, treat as a section header or main content
            if len(row) > 0 and row[0].strip():
                # Check if it looks like a header (starts with ##, has emoji, etc.)
                first_cell = row[0].strip()
                
                if first_cell.startswith('##') or any(emoji in first_cell for emoji in ['🎯', '📋', '📊', '💬', '🚀', '💡']):
                    # This is a section header
                    formatted_content.append(f"\n{first_cell}")
                else:
                    # This is regular content
                    formatted_content.append(f"• {first_cell}")
            
            # Add additional columns as sub-items if they exist
            if len(row) > 1:
                for col_idx, cell in enumerate(row[1:], 1):
                    if cell and cell.strip():
                        formatted_content.append(f"  - {cell.strip()}")
        
        return '\n'.join(formatted_content) if formatted_content else "📋 **Briefing Notes:** No content found in spreadsheet"
        
    except Exception as e:
        return f"📋 **Briefing Notes:** Error formatting spreadsheet data - {str(e)}"

def get_work_calendar_summary():
    """Get today's work calendar summary"""
    try:
        # Get today's work events
        today_events = get_work_schedule_today()
        
        # Get upcoming work events (next 3 days)
        upcoming_events = get_work_schedule_upcoming(3)
        
        return f"""📅 **Calendar Integration**

**Today's Schedule:**
{today_events}

**Next 3 Days:**
{upcoming_events}"""
        
    except Exception as e:
        return f"📅 **Calendar:** Error retrieving work calendar - {str(e)}"

def parse_briefing_sections(briefing_notes):
    """Parse briefing notes into organized sections for Discord embeds"""
    sections = {}
    current_section = None
    current_content = []
    
    lines = briefing_notes.split('\n')
    
    for line in lines:
        line = line.strip()
        if line.startswith('## '):
            # Save previous section
            if current_section:
                sections[current_section] = '\n'.join(current_content).strip()
            # Start new section
            current_section = line.replace('## ', '').strip()
            current_content = []
        elif line and current_section:
            current_content.append(line)
    
    # Save last section
    if current_section:
        sections[current_section] = '\n'.join(current_content).strip()
    
    return sections

def generate_work_briefing_embeds(briefing_type="morning"):
    """Generate work briefing as Discord embeds with proper formatting"""
    toronto_tz = pytz.timezone('America/Toronto')
    current_time = datetime.now(toronto_tz)
    
    # Read and parse briefing notes
    briefing_notes = read_briefing_notes()
    sections = parse_briefing_sections(briefing_notes)
    
    # Get calendar data
    today_events = get_work_schedule_today()
    
    if briefing_type == "morning":
        title = "🌅 Comprehensive Work Briefing"
        description = f"Morning Strategy Session - {current_time.strftime('%A, %B %d, %Y')}"
        color = 0x0F4C75
    else:
        title = "🌆 End-of-Day Work Review" 
        description = f"Daily Wrap-Up - {current_time.strftime('%A, %B %d, %Y')}"
        color = 0x2E4A66
    
    embeds = []
    
    # Main embed
    main_embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.now(timezone.utc)
    )
    
    # Add strategic context (priority section)
    if '🎯 Strategic Context' in sections:
        context = sections['🎯 Strategic Context']
        if len(context) > 1024:
            context = context[:1020] + "..."
        main_embed.add_field(
            name="🎯 Strategic Context",
            value=context,
            inline=False
        )
    
    # Add today's calendar
    if today_events and len(today_events) < 800:
        main_embed.add_field(
            name="📅 Today's Schedule",
            value=today_events,
            inline=False
        )

    # Add today's routines / recurring tasks due (from the Tasks sheet)
    tasks_due = get_tasks_due_today()
    if tasks_due and len(tasks_due) < 1024:
        main_embed.add_field(
            name="✅ Routines & Tasks Due",
            value=tasks_due,
            inline=False
        )

    embeds.append(main_embed)
    
    # Project Portfolio embed
    if '📊 Project Portfolio Metrics' in sections or '📊 IN PROGRESS PROJECTS' in sections:
        project_embed = discord.Embed(
            title="📊 Project Portfolio Status",
            color=color
        )
        
        if '📊 Project Portfolio Metrics' in sections:
            metrics = sections['📊 Project Portfolio Metrics'][:1024]
            project_embed.add_field(
                name="📊 Portfolio Metrics",
                value=metrics,
                inline=False
            )
        
        if '📊 IN PROGRESS PROJECTS' in sections:
            in_progress = sections['📊 IN PROGRESS PROJECTS']
            # Split if too long
            if len(in_progress) > 1024:
                project_embed.add_field(
                    name="🔄 Active Projects",
                    value=in_progress[:1020] + "...",
                    inline=False
                )
            else:
                project_embed.add_field(
                    name="🔄 Active Projects", 
                    value=in_progress,
                    inline=False
                )
        
        embeds.append(project_embed)
    
    # Blockers and Communications embed
    comms_embed = discord.Embed(
        title="💬 Communications & Blockers",
        color=color
    )
    
    if '⏸️ BLOCKED/WAITING PROJECTS' in sections:
        blocked = sections['⏸️ BLOCKED/WAITING PROJECTS'][:1024]
        comms_embed.add_field(
            name="⏸️ Blocked Projects",
            value=blocked,
            inline=False
        )
    
    if '💬 Communications Priorities' in sections:
        comms = sections['💬 Communications Priorities'][:1024] 
        comms_embed.add_field(
            name="💬 Priority Communications",
            value=comms,
            inline=False
        )
    
    # Only add if it has content
    if len(comms_embed.fields) > 0:
        embeds.append(comms_embed)
    
    # Add footer to last embed
    if embeds:
        embeds[-1].set_footer(text="💼 Generated by Vivian Spencer | Strategic Work Intelligence")
    
    return embeds

def generate_work_review():
    """Generate end-of-day work review briefing"""
    return generate_work_briefing_embeds(briefing_type="review")

@bot.event
async def on_error(event, *args, **kwargs):
    """Global error handler"""
    print(f"❌ Discord error in {event}: {traceback.format_exc()}")

@bot.event
async def on_message(message):
    """Enhanced message handling following team patterns"""
    try:
        if message.author == bot.user:
            return
        
        await bot.process_commands(message)
        
        is_dm = isinstance(message.channel, discord.DMChannel)
        
        # Check for briefing commands from any user/bot
        if is_briefing_command(message):
            await handle_rose_briefing_request(message)
            return
        
        # Forward fabric questions to n8n workflow (non-mentions in #fabrics)
        if (message.channel.name == 'fabrics' and 
            not bot.user.mentioned_in(message) and 
            not message.author.bot and
            len(message.content.strip()) > 3):
            
            try:
                # Forward to n8n fabric expert workflow
                async with aiohttp.ClientSession() as session:
                    payload = {
                        'content': message.content,
                        'channel_name': message.channel.name,
                        'channel_id': str(message.channel.id),
                        'id': str(message.id),
                        'author': {
                            'username': message.author.name,
                            'bot': message.author.bot
                        }
                    }
                    
                    # n8n fabric expert webhook URL
                    n8n_webhook_url = "https://briefsubstance.app.n8n.cloud/webhook/fabric-expert"
                    
                    await session.post(n8n_webhook_url, json=payload)
                    print(f"🧵 Forwarded fabric question to n8n: {message.content[:50]}...")
            except Exception as e:
                print(f"❌ Error forwarding to n8n: {e}")
            return
        
        # Check if bot is mentioned (respond anywhere when mentioned)
        if bot.user.mentioned_in(message):
            
            message_key = f"{message.author.id}_{message.content[:50]}"
            current_time = time.time()
            
            if message_key in processing_messages:
                return
            
            if message.author.id in last_response_time:
                if current_time - last_response_time[message.author.id] < 5:
                    return
            
            processing_messages.add(message_key)
            last_response_time[message.author.id] = current_time
            
            try:
                async with message.channel.typing():
                    response = await get_vivian_response(message.content, message.author.id)
                    await send_long_message(message, response)
            except Exception as e:
                print(f"❌ Message error: {e}")
                print(f"📋 Message traceback: {traceback.format_exc()}")
                try:
                    await message.reply("❌ Something went wrong with PR consultation. Please try again!")
                except:
                    pass
            finally:
                processing_messages.discard(message_key)
                    
    except Exception as e:
        print(f"❌ Message event error: {e}")
        print(f"📋 Traceback: {traceback.format_exc()}")

# ============================================================================
# ENHANCED COMMANDS
# ============================================================================

@bot.command(name='ping')
async def ping_command(ctx):
    """Test Vivian's connectivity with PR flair"""
    
    try:
        latency = round(bot.latency * 1000)
        await ctx.send(f"💼 Pong! PR response time: {latency}ms")
    except Exception as e:
        print(f"❌ Ping command error: {e}")
        await ctx.send("💼 PR ping experiencing issues.")

@bot.command(name='help')
async def help_command(ctx):
    """Enhanced help command with Discord embeds"""
    
    try:
        config = ASSISTANT_CONFIG
        
        embed = discord.Embed(
            title=f"{config['emoji']} {config['name']} - PR & Communications Commands",
            description=config['description'],
            color=config['color']
        )
        
        # Main usage
        embed.add_field(
            name="💬 AI Assistant",
            value=f"• Mention @{config['name']} for advanced PR assistance\n• Work calendar management with communications context\n• Strategic PR research and stakeholder coordination",
            inline=False
        )
        
        # Commands - Split into sections for better organization
        calendar_commands = [
            "!workbriefing - 🌅 Comprehensive 9 AM work briefing with strategic context",
            "!workreview - 🌆 End-of-day 4:45 PM review and tomorrow's prep",
            "!work-briefing - Work morning briefing with PR context and email summary",
            "!work-today - Today's work schedule", 
            "!work-upcoming [days] - Upcoming work events (default: 7)",
            "!work-schedule [timeframe] - Flexible work schedule view",
            "!work-agenda - Comprehensive work agenda overview"
        ]

        task_commands = [
            "!tasks - Recurring routines & to-dos due today",
            "!add-task <desc> | <freq> [| time] [| date] - Add a routine/to-do",
            "!done <task> - Mark a task done for today",
            "!add-event <title> | <date> [| time] [| recurrence] - Add a calendar event"
        ]

        email_commands = [
            "!priority-emails - Show unread priority emails",
            "!email-status - Email metrics and inbox overview"
        ]
        
        pr_commands = [
            "!pr-research <query> - Strategic PR research",
            "!news-monitor <query> - News monitoring and analysis",
            "!communications <topic> - Communications strategy insights"
        ]
        
        integration_commands = [
            "!export-for-rose - Export work data for Rose coordination",
            "!coordinate-with-rose - Coordinate scheduling with Rose"
        ]
        
        system_commands = [
            "!status - System status",
            "!ping - Test response time",
            "!help - This message"
        ]
        
        embed.add_field(
            name="📅 Work Calendar & Scheduling",
            value="\n".join([f"• {cmd}" for cmd in calendar_commands]),
            inline=False
        )
        
        embed.add_field(
            name="✅ Routines, Tasks & Events",
            value="\n".join([f"• {cmd}" for cmd in task_commands]),
            inline=False
        )

        embed.add_field(
            name="📧 Email Management",
            value="\n".join([f"• {cmd}" for cmd in email_commands]),
            inline=False
        )
        
        embed.add_field(
            name="🔍 PR & Communications Research",
            value="\n".join([f"• {cmd}" for cmd in pr_commands]),
            inline=False
        )
        
        embed.add_field(
            name="🤝 Rose Integration",
            value="\n".join([f"• {cmd}" for cmd in integration_commands]),
            inline=False
        )
        
        embed.add_field(
            name="⚙️ System",
            value="\n".join([f"• {cmd}" for cmd in system_commands]),
            inline=False
        )
        
        # Example requests
        embed.add_field(
            name="💡 Example AI Requests",
            value="\n".join([f"• {req}" for req in config['example_requests'][:3]]),
            inline=False
        )
        
        # Channels
        embed.add_field(
            name="🎯 Active Channels",
            value=", ".join([f"#{ch}" for ch in config['channels']]),
            inline=False
        )
        
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"❌ Help command error: {e}")
        await ctx.send("💼 Help system needs calibration. Please try again.")

@bot.command(name='status')
async def status_command(ctx):
    """PR system status with comprehensive diagnostics using Discord embeds"""
    
    try:
        config = ASSISTANT_CONFIG
        
        embed = discord.Embed(
            title=f"{config['emoji']} {config['name']} - System Status",
            description=config['description'],
            color=config['color']
        )
        
        # Core Systems
        assistant_status = "✅ Connected" if ASSISTANT_ID else "❌ Not configured"
        embed.add_field(
            name="🤖 Core Systems",
            value=f"✅ Discord Connected\n{assistant_status} OpenAI Assistant\n{'✅' if BRAVE_API_KEY else '❌'} PR Research API",
            inline=True
        )
        
        # Work Calendar & Email Integration
        calendar_status = '✅' if accessible_calendars else '❌'
        gmail_status = '✅' if gmail_service else '❌'
        embed.add_field(
            name="📅 Calendar & Email Integration",
            value=f"{calendar_status} Calendar Service\n{gmail_status} Gmail Service\n{'✅' if GMAIL_WORK_CALENDAR_ID else '❌'} Work Calendar ID",
            inline=True
        )
        
        # External APIs
        search_status = '✅' if BRAVE_API_KEY else '❌'
        embed.add_field(
            name="🔍 External APIs", 
            value=f"{search_status} Brave Search\n{search_status} News Monitoring\n🌐 PR Research Ready",
            inline=True
        )
        
        # Specialties
        embed.add_field(
            name="🎯 PR Specialties",
            value="\n".join([f"• {spec}" for spec in config['specialties']]),
            inline=False
        )
        
        # Performance & Usage
        embed.add_field(
            name="💼 PR Performance",
            value=f"• Active conversations: {len(user_conversations)}\n• Rose Integration: {'✅ Available' if accessible_calendars else '❌ Limited'}\n• Work Calendar Focus: 🇨🇦 Toronto timezone",
            inline=True
        )
        
        # Usage
        embed.add_field(
            name="💡 Usage",
            value=f"• Mention @{config['name']} for PR assistance\n• Use commands for quick work calendar functions\n• Active in: {', '.join([f'#{ch}' for ch in config['channels'][:3]])}{'...' if len(config['channels']) > 3 else ''}",
            inline=True
        )
        
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"❌ Status command error: {e}")
        await ctx.send("💼 Status diagnostics experiencing issues. Please try again.")

@bot.command(name='work-today')
async def work_today_command(ctx):
    """Today's work schedule command"""
    
    try:
        async with ctx.typing():
            schedule = get_work_schedule_today()
            await ctx.send(schedule)
    except Exception as e:
        print(f"❌ Work today command error: {e}")
        await ctx.send("💼 Today's work schedule unavailable. Please try again.")

@bot.command(name='work-upcoming')
async def work_upcoming_command(ctx, days: int = 7):
    """Upcoming work events command"""
    
    try:
        async with ctx.typing():
            days = max(1, min(days, 30))
            events = get_work_upcoming_events(days)
            await ctx.send(events)
    except Exception as e:
        print(f"❌ Work upcoming command error: {e}")
        await ctx.send("💼 Upcoming work events unavailable. Please try again.")

@bot.command(name='tasks')
async def tasks_command(ctx):
    """Show recurring tasks and to-dos due today"""
    try:
        async with ctx.typing():
            await ctx.send(get_tasks_due_today())
    except Exception as e:
        print(f"❌ Tasks command error: {e}")
        await ctx.send("✅ Tasks unavailable. Please try again.")

@bot.command(name='add-task')
async def add_task_command(ctx, *, spec: str = None):
    """Add a recurring routine or one-off to-do.

    Format:  !add-task <description> | <frequency> [| <time>] [| <date>]
    Examples:
      !add-task Morning vitamins | daily | 7:00 AM
      !add-task Team retro | weekly:Fri | 3:00 PM
      !add-task Pay rent | monthly:1
      !add-task Dentist appt | oneoff | 9:00 AM | 2026-07-02
    """
    if not spec:
        await ctx.send(
            "Usage: `!add-task <description> | <frequency> [| <time>] [| <date>]`\n"
            "Frequencies: `daily`, `weekdays`, `weekends`, `weekly:Mon,Wed`, "
            "`monthly:15`, `monthly:last`, or `oneoff` (with a date)."
        )
        return
    try:
        async with ctx.typing():
            parts = [p.strip() for p in spec.split('|')]
            task = parts[0]
            frequency = parts[1] if len(parts) > 1 else ''
            time = parts[2] if len(parts) > 2 else ''
            date = parts[3] if len(parts) > 3 else ''
            task_type = 'oneoff' if frequency.lower() == 'oneoff' else 'recurring'
            if task_type == 'oneoff':
                frequency = ''
            await ctx.send(add_task(task, task_type=task_type, frequency=frequency, time=time, date=date))
    except Exception as e:
        print(f"❌ Add-task command error: {e}")
        await ctx.send("❌ Could not add task. Please try again.")

@bot.command(name='done')
async def done_command(ctx, *, task_name: str = None):
    """Mark a task done for today:  !done Morning vitamins"""
    if not task_name:
        await ctx.send("Usage: `!done <task name>`")
        return
    try:
        async with ctx.typing():
            await ctx.send(complete_task(task_name))
    except Exception as e:
        print(f"❌ Done command error: {e}")
        await ctx.send("❌ Could not update task. Please try again.")

@bot.command(name='add-event')
async def add_event_command(ctx, *, spec: str = None):
    """Add a calendar event (one-off or recurring).

    Format:  !add-event <title> | <date> [| <time>] [| <recurrence>]
    Examples:
      !add-event Project kickoff | 2026-06-25 | 10:00 AM
      !add-event Standup | 2026-06-23 | 9:15 AM | weekdays
      !add-event Pay day | 2026-06-30 | | monthly:30
    """
    if not spec:
        await ctx.send(
            "Usage: `!add-event <title> | <date> [| <time>] [| <recurrence>]`\n"
            "Date is `YYYY-MM-DD`. Recurrence: `daily`, `weekdays`, `weekends`, "
            "`weekly:Mon,Wed`, `monthly:15`, `yearly`. Omit time for an all-day event."
        )
        return
    try:
        async with ctx.typing():
            parts = [p.strip() for p in spec.split('|')]
            title = parts[0]
            date = parts[1] if len(parts) > 1 else ''
            time = parts[2] if len(parts) > 2 else ''
            recurrence = parts[3] if len(parts) > 3 else ''
            await ctx.send(create_calendar_event(
                summary=title, date=date or None, time=time or None,
                recurrence=recurrence or None
            ))
    except Exception as e:
        print(f"❌ Add-event command error: {e}")
        await ctx.send("❌ Could not create event. Please try again.")

@bot.command(name='work-briefing')
async def work_briefing_command(ctx):
    """Work morning briefing command"""
    
    try:
        async with ctx.typing():
            briefing = get_work_morning_briefing()
            await ctx.send(briefing)
    except Exception as e:
        print(f"❌ Work briefing command error: {e}")
        await ctx.send("💼 Work briefing unavailable. Please try again.")

@bot.command(name='work-daily')
async def work_daily_command(ctx):
    """Work daily briefing - alias for work-briefing"""
    
    try:
        async with ctx.typing():
            briefing = get_work_morning_briefing()
            await ctx.send(briefing)
    except Exception as e:
        print(f"❌ Work daily command error: {e}")
        await ctx.send("💼 Work daily briefing unavailable. Please try again.")

@bot.command(name='work-morning')
async def work_morning_command(ctx):
    """Work morning briefing - alias for work-briefing"""
    
    try:
        async with ctx.typing():
            briefing = get_work_morning_briefing()
            await ctx.send(briefing)
    except Exception as e:
        print(f"❌ Work morning command error: {e}")
        await ctx.send("💼 Work morning briefing unavailable. Please try again.")

@bot.command(name='work-schedule')
async def work_schedule_command(ctx, *, timeframe: str = "today"):
    """Flexible work schedule command"""
    
    try:
        async with ctx.typing():
            timeframe_lower = timeframe.lower()
            
            if any(word in timeframe_lower for word in ["today", "now", "current"]):
                response = get_work_schedule_today()
            elif any(word in timeframe_lower for word in ["tomorrow", "next"]):
                response = get_work_upcoming_events(1)
            elif any(word in timeframe_lower for word in ["week", "7"]):
                response = get_work_upcoming_events(7)
            elif any(word in timeframe_lower for word in ["month", "30"]):
                response = get_work_upcoming_events(30)
            elif timeframe_lower.isdigit():
                days = int(timeframe_lower)
                days = max(1, min(days, 30))
                response = get_work_upcoming_events(days)
            else:
                response = get_work_schedule_today()
            
            await ctx.send(response)
    except Exception as e:
        print(f"❌ Work schedule command error: {e}")
        await ctx.send("💼 Work schedule view unavailable. Please try again.")

@bot.command(name='work-agenda')
async def work_agenda_command(ctx):
    """Work agenda command"""
    
    try:
        async with ctx.typing():
            today_schedule = get_work_schedule_today()
            tomorrow_events = get_work_upcoming_events(1)
            
            agenda = f"📋 **Work Agenda Overview**\n\n{today_schedule}\n\n**Tomorrow:**\n{tomorrow_events}"
            
            if len(agenda) > 1900:
                agenda = agenda[:1900] + "\n\n💼 *Use `!work-today` and `!work-upcoming` for detailed views*"
            
            await ctx.send(agenda)
    except Exception as e:
        print(f"❌ Work agenda command error: {e}")
        await ctx.send("💼 Work agenda unavailable. Please try again.")

@bot.command(name='export-for-rose')
async def export_for_rose_command(ctx):
    """Export work calendar data for Rose integration"""
    
    try:
        async with ctx.typing():
            export_data = export_work_data_for_rose()
            
            if export_data['status'] == 'success':
                response = f"📊 **Work Data Export for Rose:**\n\n{export_data['message']}\n\n"
                
                if export_data['work_events']:
                    response += "**Sample Work Events:**\n"
                    for event in export_data['work_events'][:3]:
                        response += f"• {event['date']} at {event['time']}: {event['title']}\n"
                    
                    if len(export_data['work_events']) > 3:
                        response += f"\n*...and {len(export_data['work_events']) - 3} more events*"
                
                if export_data['pr_insights']:
                    response += "\n\n**PR Insights:**\n"
                    for insight in export_data['pr_insights'][:2]:
                        response += f"• {insight['insight']}\n"
                        
                response += f"\n\n🤝 **Rose Integration:** Data ready for executive briefing coordination"
            else:
                response = f"❌ **Export Failed:** {export_data['message']}"
            
            await ctx.send(response)
    except Exception as e:
        print(f"❌ Export for Rose command error: {e}")
        await ctx.send("💼 Export for Rose unavailable. Please try again.")

@bot.command(name='pr-research')
async def pr_research_command(ctx, *, query: str = None):
    """PR research command"""
    
    try:
        if not query:
            await ctx.send("💼 **PR Research Usage:** `!pr-research <your PR query>`\n\nExamples:\n• `!pr-research crisis communication strategies`\n• `!pr-research media relations best practices`")
            return
        
        async with ctx.typing():
            results, sources = await pr_research_enhanced(query, "pr communications", 3)
            
            response = f"💼 **PR Research:** {query}\n\n{results}"
            
            if sources:
                response += "\n\n📚 **PR Sources:**\n"
                for source in sources:
                    response += f"({source['number']}) {source['title']} - {source['domain']}\n"
            
            await send_long_message(ctx.message, response)
            
    except Exception as e:
        print(f"❌ PR research command error: {e}")
        await ctx.send("💼 PR research unavailable. Please try again.")

@bot.command(name='news-monitor')
async def news_monitor_command(ctx, *, query: str = None):
    """News monitoring command"""
    
    try:
        if not query:
            await ctx.send("📰 **News Monitor Usage:** `!news-monitor <your news query>`\n\nExamples:\n• `!news-monitor technology industry trends`\n• `!news-monitor crisis communication examples`")
            return
        
        async with ctx.typing():
            results, sources = await news_monitoring_search(query, 5)
            
            response = f"📰 **News Monitor:** {query}\n\n{results}"
            
            if sources:
                response += "\n\n📚 **News Sources:**\n"
                for source in sources:
                    response += f"({source['number']}) {source['title']} - {source['domain']}\n"
            
            await send_long_message(ctx.message, response)
            
    except Exception as e:
        print(f"❌ News monitor command error: {e}")
        await ctx.send("📰 News monitoring unavailable. Please try again.")

@bot.command(name='communications')
async def communications_command(ctx, *, topic: str = None):
    """Communications strategy insights command"""
    
    try:
        if not topic:
            await ctx.send("💼 **Communications Usage:** `!communications <communications topic>`\n\nExamples:\n• `!communications stakeholder engagement`\n• `!communications internal communications`")
            return
        
        async with ctx.typing():
            user_id = str(ctx.author.id)
            comms_query = f"communications strategy insights for {topic} stakeholder engagement PR"
            response = await get_vivian_response(comms_query, user_id)
            await send_long_message(ctx.message, response)
            
    except Exception as e:
        print(f"❌ Communications command error: {e}")
        await ctx.send("💼 Communications insights unavailable. Please try again.")

@bot.command(name='coordinate-with-rose')
async def coordinate_with_rose_command(ctx):
    """Coordinate with Rose command"""
    
    try:
        async with ctx.typing():
            user_id = str(ctx.author.id)
            coordination_query = "coordinate my work calendar with Rose for executive briefing integration"
            response = await get_vivian_response(coordination_query, user_id)
            await send_long_message(ctx.message, response)
            
    except Exception as e:
        print(f"❌ Coordinate with Rose command error: {e}")
        await ctx.send("💼 Rose coordination unavailable. Please try again.")

@bot.command(name='workbriefing')
async def workbriefing_command(ctx):
    """Comprehensive 9 AM work briefing with strategic context and calendar integration"""
    
    try:
        print("🌅 Generating comprehensive work briefing...")
        
        # Generate the comprehensive briefing embeds
        briefing_embeds = generate_work_briefing_embeds(briefing_type="morning")
        
        # Send each embed with a small delay for better presentation
        for i, embed in enumerate(briefing_embeds):
            await ctx.send(embed=embed)
            if i < len(briefing_embeds) - 1:  # Don't delay after the last embed
                await asyncio.sleep(0.5)
        
        print("✅ Work briefing sent successfully")
        
    except Exception as e:
        print(f"❌ Work briefing command error: {e}")
        import traceback
        traceback.print_exc()
        await ctx.send("💼 Work briefing unavailable. Please try again.")

@bot.command(name='workreview')
async def workreview_command(ctx):
    """End-of-day 4:45 PM work review and tomorrow's prep"""
    
    try:
        print("🌆 Generating end-of-day work review...")
        
        # Generate the review briefing embeds
        review_embeds = generate_work_briefing_embeds(briefing_type="review")
        
        # Send each embed with a small delay for better presentation
        for i, embed in enumerate(review_embeds):
            await ctx.send(embed=embed)
            if i < len(review_embeds) - 1:  # Don't delay after the last embed
                await asyncio.sleep(0.5)
        
        print("✅ Work review sent successfully")
        
    except Exception as e:
        print(f"❌ Work review command error: {e}")
        import traceback
        traceback.print_exc()
        await ctx.send("💼 Work review unavailable. Please try again.")

# ============================================================================
# ERROR HANDLING
# ============================================================================

@bot.event
async def on_command_error(ctx, error):
    """Enhanced error handling for all commands"""
    if isinstance(error, commands.CommandNotFound):
        return
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Missing required information. Use `!help` for command usage.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send(f"❌ Invalid argument. Use `!help` for command usage.")
    elif isinstance(error, commands.CommandOnCooldown):
        await ctx.send(f"💼 PR office is busy. Please wait {error.retry_after:.1f} seconds.")
    else:
        print(f"❌ Command error: {error}")
        await ctx.send("❌ Command error occurred. Please try again.")

# ============================================================================
# AUTOMATED SCHEDULING FUNCTIONS
# ============================================================================

async def send_automated_work_briefing():
    """Automatically send 9 AM work briefing to specific channel (weekdays only)"""
    try:
        # Check if it's a weekday (Monday=0, Sunday=6)
        toronto_tz = pytz.timezone('America/Toronto')
        current_day = datetime.now(toronto_tz).weekday()
        
        if current_day >= 5:  # Saturday=5, Sunday=6
            print(f"🌅 Skipping automated work briefing - weekend detected")
            return
        
        # Target specific channel by ID
        target_channel_id = 1400672908610769027  # Update this to your target channel ID
        target_channel = bot.get_channel(target_channel_id)
        
        if target_channel:
            print(f"🌅 Automated work briefing (weekday) - sending to #{target_channel.name}")
            
            # Generate the comprehensive briefing embeds
            briefing_embeds = generate_work_briefing_embeds(briefing_type="morning")
            
            # Send each embed with a small delay for better presentation
            for i, embed in enumerate(briefing_embeds):
                await target_channel.send(embed=embed)
                if i < len(briefing_embeds) - 1:  # Don't delay after the last embed
                    await asyncio.sleep(0.5)
            
            print("✅ Automated work briefing sent successfully")
            
        else:
            print(f"❌ Target channel not found for automated work briefing")
            
    except Exception as e:
        print(f"❌ Automated work briefing error: {e}")

async def send_automated_work_review():
    """Automatically send 4:30 PM work review to specific channel (weekdays only)"""
    try:
        # Check if it's a weekday (Monday=0, Sunday=6)
        toronto_tz = pytz.timezone('America/Toronto')
        current_day = datetime.now(toronto_tz).weekday()
        
        if current_day >= 5:  # Saturday=5, Sunday=6
            print(f"🌆 Skipping automated work review - weekend detected")
            return
        
        # Target specific channel by ID
        target_channel_id = 1400672908610769027  # Update this to your target channel ID
        target_channel = bot.get_channel(target_channel_id)
        
        if target_channel:
            print(f"🌆 Automated work review (weekday) - sending to #{target_channel.name}")
            
            # Generate the review briefing embeds
            review_embeds = generate_work_briefing_embeds(briefing_type="review")
            
            # Send each embed with a small delay for better presentation
            for i, embed in enumerate(review_embeds):
                await target_channel.send(embed=embed)
                if i < len(review_embeds) - 1:  # Don't delay after the last embed
                    await asyncio.sleep(0.5)
            
            print("✅ Automated work review sent successfully")
            
        else:
            print(f"❌ Target channel not found for automated work review")
            
    except Exception as e:
        print(f"❌ Automated work review error: {e}")

@bot.command(name='priority-emails')
async def priority_emails_command(ctx, max_emails: int = 5):
    """Show priority unread emails command"""
    
    try:
        async with ctx.typing():
            max_emails = max(1, min(max_emails, 10))  # Limit between 1-10
            emails = get_priority_emails(max_emails)
            await ctx.send(emails)
    except Exception as e:
        print(f"❌ Priority emails command error: {e}")
        await ctx.send("📧 Priority emails unavailable. Please try again.")

@bot.command(name='email-status')
async def email_status_command(ctx):
    """Show email metrics and status"""
    
    try:
        async with ctx.typing():
            metrics = get_email_metrics()
            await ctx.send(metrics)
    except Exception as e:
        print(f"❌ Email status command error: {e}")
        await ctx.send("📧 Email status unavailable. Please try again.")

@bot.command(name='links')
async def links_command(ctx):
    """Show Vivian's professional resource links"""
    
    try:
        embed = discord.Embed(
            title="💼 Vivian Spencer's Resources",
            description="Professional tools, workspaces, and career resources",
            color=0x1976D2  # Professional blue
        )
        
        embed.add_field(
            name="📧 Professional Communication",
            value="• [Vivian's Work Email](mailto:vivian-work@proton.me)",
            inline=False
        )
        
        embed.add_field(
            name="🄽 Workspace & Planning",
            value="• [Notion - Vivian Spencer Work](https://www.notion.so/Vivian-Spencer_Work-2497533df46280d6ba17c472371354c6?source=copy_link)",
            inline=False
        )
        
        embed.add_field(
            name="📃 Professional Documents",
            value="• [BG CV 2025](https://docs.google.com/document/d/1Ei7nDb2ATinydTYr-bKiJMMJewtRJqO0MAOGU0zsQKA/edit?tab=t.0)",
            inline=False
        )
        
        await ctx.send(embed=embed)
        
    except Exception as e:
        print(f"❌ Links command error: {e}")
        await ctx.send("❌ Error displaying resource links. Please try again.")

# Add test commands for the automated functions
@bot.command(name='test-work-briefing')
async def test_work_briefing_command(ctx):
    """Test the automated work briefing function"""
    
    await ctx.send("🧪 Testing automated work briefing function...")
    await send_automated_work_briefing()

@bot.command(name='test-work-review')
async def test_work_review_command(ctx):
    """Test the automated work review function"""
    
    await ctx.send("🧪 Testing automated work review function...")
    await send_automated_work_review()

# ============================================================================
# MAIN EXECUTION
# ============================================================================

if __name__ == "__main__":
    try:
        bot.run(DISCORD_TOKEN)
    except Exception as e:
        print(f"❌ CRITICAL: Bot failed to start: {e}")
        exit(1)