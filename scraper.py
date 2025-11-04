import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from pathlib import Path
import time
import re
import requests
import base64

# args
headless = False
chrome_version = 141
url = "https://collections.carlos.emory.edu/advancedsearch/Objects/beginDate%3A1930%3BendDate%3A1930%3BmediaExistence%3Atrue/table"
timeout = 15
data_dir = Path("artifact_data")
data_dir.mkdir(exist_ok=True)


# make it look like a real user browser
options = uc.ChromeOptions()
if headless:
    options.add_argument("--headless=new")
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
options.add_argument("--disable-blink-features=AutomationControlled")
options.add_argument("--disable-infobars")
options.add_argument("--start-maximized")
options.add_argument("--window-size=1920,1080")

# init undetected chrome
driver = uc.Chrome(options=options, version_main=chrome_version)

try:
    driver.set_page_load_timeout(timeout)
    driver.get(url)

    # wait for page to load
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )
        time.sleep(2)
    except Exception:
        pass

    def wait_for_table():
        """Wait for table rows to appear and then return them"""
        WebDriverWait(driver, timeout).until(
            EC.presence_of_all_elements_located((By.CSS_SELECTOR, "#tableView tr.item"))
        )
        return driver.find_elements(By.CSS_SELECTOR, "#tableView tr.item")
    
    def clean_filename(filename):
        return "".join(c for c in filename if c.isalpha() or c.isdigit() or c==" " or c==".").rstrip()

    try:
        driver.get(url)
        rows = wait_for_table()
        row = rows[0]

        # click the title
        title_link = row.find_element(By.CSS_SELECTOR, "td.titleClass a")
        driver.execute_script("arguments[0].scrollIntoView(true);", title_link)
        title_link.click()


        # wait for the object page and get total objects count
        total_objects = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "span.emuseum-detail-resultcount"))
        ).text.strip().split()[-1]
        print(f"Total objects to process: {total_objects}")

        for idx in range(int(total_objects)):
            # updating the idx param in the url doesnt work so we have to click next button
            if idx > 0:
                next_button = WebDriverWait(driver, timeout).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "a.emuseum-pager-button.next-page-link"))
                )
                driver.execute_script("arguments[0].scrollIntoView(true);", next_button)
                next_button.click()
            

            # wait for page and get object id
            obj_id = WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "div.detailField.invnoField span.detailFieldValue"))
            ).text.strip()

            # save object page's html
            obj_path = Path(data_dir, f"artifact_{idx}")
            obj_path.mkdir(exist_ok=True)
            obj_path = Path(obj_path, clean_filename(obj_id)+".html")
            obj_path.write_text(driver.page_source, encoding="utf-8")
            print(f"Saved html for {obj_id}")

            # save object's image
            # url format:
            # https://collections.carlos.emory.edu/internal/media/dispatcher/69559/full
            img_elem = driver.find_element(By.CSS_SELECTOR, "div.emuseum-img-wrap img")
            img_url = img_elem.get_attribute("src").replace("/preview", "/full") # get high res image
            print(img_url)
            # set cookies and headers from selenium since we use requests
            cookies = {c['name']: c['value'] for c in driver.get_cookies()}
            headers = {"User-Agent": driver.execute_script("return navigator.userAgent;")}
            response = requests.get(img_url, headers=headers, cookies=cookies, stream=True)
            response.raise_for_status()
            img_data = response.content
            img_path = Path(data_dir, f"artifact_{idx}", clean_filename(obj_id)+".jpg")
            img_path.write_bytes(img_data)
            print(f"Saved image for {obj_id}")

    except Exception as e:
        print(e)

finally:
    driver.quit()