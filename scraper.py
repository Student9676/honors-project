import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from pathlib import Path
import time
import requests
from bs4 import BeautifulSoup
import json

# args
headless = False
chrome_version = 141
url = "https://collections.carlos.emory.edu/advancedsearch/Objects/endDate%3A1930%3BlabelText%3A*%3BmediaExistence%3Atrue/table?sort=invno-asc"
timeout = 15
data_dir = Path("artifact_data")
data_dir.mkdir(exist_ok=True)
log_file = Path("last_obj.log")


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
time.sleep(5)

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
    time.sleep(5)

    def get_rows():
        return WebDriverWait(driver, timeout).until(
            EC.presence_of_all_elements_located((By.CSS_SELECTOR, "#tableView tr.item"))
        )

    def clean_filename(filename):
        return "".join(c for c in filename if c.isalpha() or c.isdigit() or c==" " or c==".").rstrip()

    try:
        resume_idx = 0

        # if we are resuming, find the row of the last processed object
        if log_file.exists():
            # read logs
            with open(log_file, "r") as f:
                lines = f.readlines()
                last_idx = int(lines[0].split(": ")[1].strip())
                last_obj_id = lines[1].split(": ")[1].strip()
            print(f"Resuming from last processed object index: {last_idx}, ID: {last_obj_id}")

            # click on first item
            rows = get_rows()
            row = rows[0]
            title_link = row.find_element(By.CSS_SELECTOR, "td.titleClass a")
            driver.execute_script("arguments[0].scrollIntoView(true);", title_link)
            title_link.click()

            # go through objects until we find the last processed one
            curr_obj_num = 1
            while curr_obj_num < last_idx + 1:
                # save urls on this run through
                curr_obj_id = WebDriverWait(driver, timeout).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "div.detailField.invnoField span.detailFieldValue"))
                ).text.strip()
                obj_json_path = Path(data_dir, f"artifact_{curr_obj_num-1}", clean_filename(curr_obj_id)+".json")
                with open(obj_json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    data["url"] = driver.current_url.split("?")[0]
                with open(obj_json_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)

                # go to next object
                next_button = WebDriverWait(driver, timeout).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "a.emuseum-pager-button.next-page-link"))
                )
                driver.execute_script("arguments[0].scrollIntoView(true);", next_button)
                next_button.click()

                # update current object number / idx
                curr_obj_num = WebDriverWait(driver, timeout).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "span.emuseum-detail-resultcount"))
                ).text.strip().split()[0]
                curr_obj_num = int(curr_obj_num.replace(",", ""))
            
            resume_idx = curr_obj_num - 1

        else:
            print("Starting fresh scrape")
    
            rows = get_rows()
            row = rows[0]

            # click the title of first object or the object to resume from
            title_link = row.find_element(By.CSS_SELECTOR, "td.titleClass a")
            driver.execute_script("arguments[0].scrollIntoView(true);", title_link)
            title_link.click()

        # get total objects count
        total_objects = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "span.emuseum-detail-resultcount"))
        ).text.strip().split()[-1]
        total_objects = int(total_objects.replace(",", ""))
        print(f"Total objects to process: {total_objects}\n")

        prev_obj_id = None
        for idx in range(resume_idx, total_objects, 1): # resume from last processed idx or 0 if fresh run
            print(f"Processing object {idx}")

            # click next button if not the first object and not resuming
            if idx != 0 and idx != resume_idx:
                next_button = WebDriverWait(driver, timeout).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "a.emuseum-pager-button.next-page-link"))
                )
                driver.execute_script("arguments[0].scrollIntoView(true);", next_button)
                next_button.click()
            time.sleep(1)

            # wait for page and get object id
            obj_id = WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "div.detailField.invnoField span.detailFieldValue"))
            ).text.strip()

            if obj_id == prev_obj_id:
                raise Exception(f"Stuck on the same object ID: {obj_id}. Exiting to avoid infinite loop.")
            prev_obj_id = obj_id

            # save object page's html
            obj_html_path = Path(data_dir, f"artifact_{idx}")
            obj_html_path.mkdir(exist_ok=True)
            obj_html_path = Path(obj_html_path, clean_filename(obj_id)+".html")
            obj_html_path.write_text(driver.page_source, encoding="utf-8")
            print(f"Saved html for {obj_id}")

            # get object data
            with open(obj_html_path, "r", encoding="utf-8") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
            data = {}
            details_container = soup.find("div", class_="item-details-inner")
            for field in details_container.find_all(class_="detailField"):
                # get label
                label_tag = field.find(class_="detailFieldLabel")
                label = label_tag.get_text(strip=True) if label_tag else field.get("class", ["unknown_field"])[0]
                # get text value
                value_tags = field.find_all(class_="detailFieldValue")
                if value_tags:
                    value_texts = [v.get_text(strip=True) for v in value_tags if v.get_text(strip=True)]
                    value = value_texts[0] if len(value_texts) == 1 else value_texts
                elif field.find("h1"):
                    h1 = field.find("h1") # title
                    value = h1.get_text(strip=True)
                elif field.find(class_="toggleContent"):
                    toggle_content = field.find(class_="toggleContent")
                    value = toggle_content.get_text(strip=True)
                else:
                    value = field.get_text(strip=True)
                # add data to dict
                if label in data:
                    if isinstance(data[label], list):
                        data[label].append(value)
                    else:
                        data[label] = [data[label], value]
                else:
                    data[label] = value
                data["url"] = driver.current_url.split("?")[0]
            # save object data as json
            obj_json_path = Path(data_dir, f"artifact_{idx}", clean_filename(obj_id)+".json")
            with open(obj_json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            print(f"Extracted data for {obj_id}")

            # save object's image
            # url format:
            # https://collections.carlos.emory.edu/internal/media/dispatcher/69559/full
            img_elem = driver.find_element(By.CSS_SELECTOR, "div.emuseum-img-wrap img")
            img_url = img_elem.get_attribute("src").replace("/preview", "/full") # get high res image
            # set cookies and headers from selenium since we use requests
            cookies = {c['name']: c['value'] for c in driver.get_cookies()}
            headers = {"User-Agent": driver.execute_script("return navigator.userAgent;")}
            response = requests.get(img_url, headers=headers, cookies=cookies, stream=True)
            response.raise_for_status()
            img_data = response.content
            img_path = Path(data_dir, f"artifact_{idx}", clean_filename(obj_id)+".jpg")
            img_path.write_bytes(img_data)
            print(f"Saved image for {obj_id}\n")

            # # wait for a random time to be nice to the server
            # if idx % 10 == 0 and idx != 0:
            #     wait_secs = random.randint(30, 60)
            #     time.sleep(wait_secs)

        # delete log file after successful scrape
        log_file.unlink(missing_ok=True)

    except Exception as e:
        print(f"ERROR: {e}")
        # save logs to enable resuming
        with open(log_file, "w") as log_file:
            log_file.write(f"Last processed object index: {idx}\n")
            log_file.write(f"Last processed object ID: {obj_id}\n")
            log_file.write(f"Error: {str(e)}\n")
        raise e

finally:
    driver.quit()