import urllib.request
import urllib.parse
import re
import sys

class MyAnimeListNativeExtractor:
    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5"
        }

    def get_anime_id(self, query: str) -> str:
        query_encoded = urllib.parse.quote(query)
        url = f"https://myanimelist.net/search/all?q={query_encoded}&cat=anime"
        
        try:
            req = urllib.request.Request(url, headers=self.headers)
            with urllib.request.urlopen(req) as response:
                current_url = response.geturl()
                url_match = re.search(r'myanimelist\.net/anime/(\d+)', current_url)
                if url_match and "search/all" not in current_url:
                    return url_match.group(1)

                html_content = response.read().decode('utf-8', errors='ignore')
                
                # Búsqueda infalible: Solo atrapa enlaces que tengan la etiqueta específica de un "resultado de búsqueda"
                regex = r'href="https://myanimelist\.net/anime/(\d+)/[^"]*"[^>]*data-l-module-id="anime-search-result"'
                match = re.search(regex, html_content)
                
                if match:
                    return match.group(1)
                    
                return None
                
        except Exception as e:
            print(f"[Error] Falló la petición: {e}", file=sys.stderr)
            return None

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 mal_extractor.py \"nombre del anime\"", file=sys.stderr)
        sys.exit(1)
        
    query = " ".join(sys.argv[1:])
    
    extractor = MyAnimeListNativeExtractor()
    anime_id = extractor.get_anime_id(query)
    
    if anime_id:
        print(f"{anime_id}")
    else:
        print("No se encontró el anime", file=sys.stderr)
        sys.exit(1)