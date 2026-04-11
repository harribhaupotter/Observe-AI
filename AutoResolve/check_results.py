import urllib.request
import urllib.parse
import json
import time

BASE_URL = "http://localhost:8000/api/v1"

def check_incidents():
    req = urllib.request.Request(f"{BASE_URL}/incidents/")
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            incidents = data.get("incidents", [])
            print(f"Total incidents from API: {len(incidents)}")
            
            # Show the top 10 most recent
            for inc in incidents[:10]:
                print("-" * 40)
                print(f"Title: {inc['title']}")
                
                # The analysis is a separate entity/table normally fetched through /analysis
                # but let's see if actions_taken or similar is present on the list model if eagerly loaded
                analysis = inc.get("ai_analysis", {})
                
                # Fetch detailed analysis for this incident
                an_req = urllib.request.Request(f"{BASE_URL}/incidents/{inc['id']}/analysis")
                try:
                    with urllib.request.urlopen(an_req) as an_resp:
                        an_data = json.loads(an_resp.read().decode('utf-8'))
                        print(f"Strategy: {an_data.get('strategy', 'unknown')}")
                        print(f"Auto fix applied: {an_data.get('auto_fix_applied')}")
                        
                        actions = an_data.get("actions_taken", [])
                        if actions:
                            action_names = [a.get("action") for a in actions]
                            print(f"Actions Taken: {action_names}")
                        else:
                            print("Actions Taken: None")
                            
                        print(f"Pod Reason: {an_data.get('pod_reason')}")
                        
                except Exception as e:
                    print(f"No analysis found or error: {e}")
                    
    except Exception as e:
        print(f"Error fetching incidents: {e}")

if __name__ == "__main__":
    check_incidents()
