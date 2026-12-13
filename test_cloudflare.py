import os
import requests

account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
api_token = os.getenv("CLOUDFLARE_API_TOKEN")

if not account_id or not api_token:
    print("ERREUR : variables Cloudflare manquantes.")
else:
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    )

    try:
        response = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json"
            },
            json={
                "messages": [
                    {"role": "user", "content": "Réponds simplement : Cloudflare fonctionne."}
                ]
            },
            timeout=60
        )

        print("STATUT HTTP :", response.status_code)
        print("RÉSULTAT :", response.text[:2000])

    except Exception as e:
        print("ERREUR :", type(e).__name__, str(e))
