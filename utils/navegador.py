USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def obter_html_renderizado(url: str) -> str | None:
    return _html_selenium(url) or _html_playwright(url)


def _html_playwright(url: str) -> str | None:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            navegador = p.chromium.launch(headless=True)
            try:
                pagina = navegador.new_page(
                    user_agent=USER_AGENT,
                    locale="pt-BR",
                    viewport={"width": 1920, "height": 1080},
                )
                pagina.goto(url, wait_until="domcontentloaded", timeout=60000)
                try:
                    pagina.wait_for_load_state("networkidle", timeout=15000)
                except Exception:
                    pass
                return pagina.content()
            finally:
                navegador.close()
    except Exception:
        return None


def _html_selenium(url: str) -> str | None:
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
    except Exception:
        return None

    options = Options()
    for argumento in (
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--window-size=1920,1080",
        "--lang=pt-BR",
        f"--user-agent={USER_AGENT}",
    ):
        options.add_argument(argumento)

    driver = None
    try:
        driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=options,
        )
        driver.get(url)
        return driver.page_source
    except Exception:
        return None
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass


def melhor_do_srcset(srcset: str, pontuar) -> str | None:
    melhor_url, melhor_score = None, -1.0
    for parte in srcset.split(","):
        pedacos = parte.strip().split()
        if not pedacos:
            continue
        score = pontuar(pedacos[1]) if len(pedacos) > 1 else 0.0
        if score >= melhor_score:
            melhor_score = score
            melhor_url = pedacos[0]
    return melhor_url
