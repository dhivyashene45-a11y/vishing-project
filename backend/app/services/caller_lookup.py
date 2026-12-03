import requests
import sqlite3
import time
from datetime import datetime, timedelta

class CallerLookupService:
    def __init__(self, db_path="vishing.db"):
        self.db_path = db_path
        self.cache = {}  # Simple in-memory cache
        
    def lookup(self, phone_number):
        """Three-tier lookup: Truecaller -> Local DB -> Heuristic"""
        
        # Check cache first
        if phone_number in self.cache:
            cached_result = self.cache[phone_number]
            if cached_result['timestamp'] > datetime.utcnow() - timedelta(hours=24):
                return cached_result['result']
        
        # Tier 1: Truecaller API
        result = self._truecaller_lookup(phone_number)
        if result and result.get('risk_score') is not None:
            self._cache_result(phone_number, result)
            return result
        
        # Tier 2: Local scam number database
        result = self._local_db_lookup(phone_number)
        if result:
            self._cache_result(phone_number, result)
            return result
        
        # Tier 3: Heuristic fallback
        result = self._heuristic_lookup(phone_number)
        self._cache_result(phone_number, result)
        return result
    
    def _truecaller_lookup(self, phone_number):
        """Query Truecaller API"""
        try:
            # Replace with your Truecaller API endpoint
            response = requests.get(
                f"https://api.truecaller.com/v1/lookup?phone={phone_number}",
                timeout=2
            )
            if response.status_code == 200:
                data = response.json()
                # Convert to standard format
                return {
                    'risk_score': data.get('spam_score', 0) * 100,
                    'risk_label': 'High' if data.get('spam_score', 0) > 0.7 else 'Medium' if data.get('spam_score', 0) > 0.4 else 'Low',
                    'source': 'Truecaller',
                    'reports': data.get('report_count', 0)
                }
        except:
            pass
        return None
    
    def _local_db_lookup(self, phone_number):
        """Check local SQLite database for scam numbers"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT source FROM scam_numbers WHERE phone_number = ?",
            (phone_number,)
        )
        result = cursor.fetchone()
        conn.close()
        
        if result:
            return {
                'risk_score': 85,  # High risk for confirmed scam numbers
                'risk_label': 'High',
                'source': f'Local DB ({result[0]})',
                'reports': 0
            }
        return None
    
    def _heuristic_lookup(self, phone_number):
        """Fallback heuristic based on number patterns"""
        risk_score = 30  # Default low
        
        # International numbers from unknown countries get higher risk
        if phone_number.startswith('+') and not phone_number.startswith('+60'):
            risk_score = 60
        
        # Unknown international numbers get medium risk
        if len(phone_number) > 12:
            risk_score = 50
        
        return {
            'risk_score': risk_score,
            'risk_label': 'Medium' if risk_score > 50 else 'Low' if risk_score < 40 else 'Medium',
            'source': 'Heuristic',
            'reports': 0
        }
    
    def _cache_result(self, phone_number, result):
        """Cache lookup results"""
        self.cache[phone_number] = {
            'timestamp': datetime.utcnow(),
            'result': result
        }