import json
import requests
from bs4 import BeautifulSoup


def _to_24h(time_str: str) -> str:
    """Convert a 12-hour time string like '12:30 AM' or '7:15 PM' to 24-hour 'HH:MM'."""
    cleaned = time_str.strip().upper()
    if "PM" in cleaned:
        parts = cleaned.replace("PM", "").strip().split(":")
        if len(parts) == 2 and parts[0].isdigit():
            hour = int(parts[0])
            hour = 12 if hour == 12 else hour + 12
            return f"{hour:02d}:{parts[1].strip()}"
    elif "AM" in cleaned:
        parts = cleaned.replace("AM", "").strip().split(":")
        if len(parts) == 2 and parts[0].isdigit():
            hour = int(parts[0])
            hour = 0 if hour == 12 else hour
            return f"{hour:02d}:{parts[1].strip()}"
    return time_str.strip()


def get_jamjar_films(timeout: int = 10):
    """
    Scrapes the 'Now Playing' page of Jam Jar Cinema to extract movie titles
    and their showtimes in 24-hour format.
    """
    url = "https://www.jamjarcinema.com/now-playing"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/91.0.4472.124 Safari/537.36"
        )
    }

    try:
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        app_container = soup.find("div", id="q-app")
        if not app_container:
            print("Jam Jar scraper: could not find #q-app container")
            return None

        links = app_container.find_all("a")
        movie_data = {}

        i = 0
        while i < len(links) - 1:
            url1 = links[i].get("href") or ""
            url2 = links[i + 1].get("href") or ""

            if "/movie/" in url1 and "/checkout/" in url2:
                title = links[i].get_text(strip=True)
                movie_data.setdefault(title, [])

                while i + 1 < len(links):
                    next_href = links[i + 1].get("href") or ""
                    if "/checkout" not in next_href:
                        break
                    showtime = _to_24h(links[i + 1].get_text(strip=True))
                    movie_data[title].append(showtime)
                    i += 1
            else:
                i += 1

        return movie_data

    except requests.exceptions.RequestException as e:
        print(f"Error fetching Jam Jar Cinema URL: {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred while scraping films: {e}")
        return None


if __name__ == "__main__":
    print("Starting Jam Jar Cinema scraper...")
    films = get_jamjar_films()

    if films:
        print(f"\nSuccessfully extracted {len(films)} movies:")
        print(json.dumps(films, indent=4))
    else:
        print("\nFailed to extract movie data.")
