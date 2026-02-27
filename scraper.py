import requests
import re
import time
import random
import urllib.parse
from typing import Optional

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.digikala.com/",
}

CATEGORY_MAP = {
    "category-mobile":             (77,   "موبایل"),
    "category-mobile-phone":       (None, "گوشی موبایل"),
    "category-mobile-accessories": (5649, "لوازم جانبی موبایل"),
    "category-laptop":             (4,    "لپ تاپ"),
    "category-notebook":           (4,    "لپ تاپ"),
    "category-tablet":             (13,   "تبلت"),
    "category-tv":                 (7,    "تلویزیون"),
    "category-audio-video":        (3,    "صوتی تصویری"),
    "category-camera":             (6,    "دوربین"),
    "category-gaming":             (5,    "گیمینگ"),
    "category-small-appliances":   (2,    "لوازم خانگی کوچک"),
    "category-major-appliances":   (1,    "لوازم خانگی بزرگ"),
    "category-personal-care":      (244,  "بهداشت و زیبایی"),
    "category-books":              (338,  "کتاب"),
    "category-toy":                (457,  "اسباب بازی"),
    "category-sport":              (394,  "ورزشی"),
    "category-clothing":           (448,  "پوشاک"),
    "category-shoes":              (356,  "کفش"),
    "category-watches":            (394,  "ساعت"),
    "category-bag":                (2685, "کیف"),
}


# ── ابزارها ───────────────────────────────────────────────────────────────────
def clean_image_url(url: str) -> str:
    """حذف پارامترهای resize برای تصویر با کیفیت کامل"""
    if not url:
        return ""
    return url.split("?")[0]


def extract_product_id(url: str) -> Optional[str]:
    match = re.search(r"dkp-(\d+)", url, re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.search(r"(\d{5,})", url)
    if match:
        return match.group(1)
    return None


# ── پارس URL جستجو ────────────────────────────────────────────────────────────
def parse_digikala_search_url(url: str) -> dict:
    result = {
        "category_slug": None,
        "category_id":   None,
        "brand_slug":    None,
        "query":         None,
    }
    m = re.search(r"categories\[?\]?(\d+)", url)
    if m:
        result["category_id"] = int(m.group(1))
        return result

    m = re.search(r"[?&]q=([^&]+)", url)
    if m:
        result["query"] = urllib.parse.unquote_plus(m.group(1))
        return result

    m = re.search(r"/search/([^/?]+)(?:/([^/?]+))?", url)
    if m:
        first  = m.group(1).rstrip("/")
        second = (m.group(2) or "").rstrip("/")
        if first.startswith("category-"):
            result["category_slug"] = first
            if second:
                result["brand_slug"] = second
        elif first.isdigit():
            result["category_id"] = int(first)
            if second:
                result["brand_slug"] = second
        else:
            result["query"] = first
        return result

    url_clean = url.strip().rstrip("/")
    if url_clean.isdigit():
        result["category_id"] = int(url_clean)
    elif re.match(r"^[a-z0-9\-]+$", url_clean):
        if url_clean.startswith("category-"):
            result["category_slug"] = url_clean
        else:
            result["query"] = url_clean
    else:
        result["query"] = url_clean
    return result


def resolve_category_id(slug: str) -> Optional[int]:
    entry = CATEGORY_MAP.get(slug)
    return entry[0] if entry else None


def resolve_category_query(slug: str) -> Optional[str]:
    entry = CATEGORY_MAP.get(slug)
    return entry[1] if entry else slug.replace("category-", "").replace("-", " ")


def build_api_url(parsed: dict, page: int) -> Optional[str]:
    base   = "https://api.digikala.com/v1/search/"
    params = [f"page={page}"]

    cat_id   = parsed.get("category_id")
    cat_slug = parsed.get("category_slug", "") or ""
    brand    = parsed.get("brand_slug", "") or ""
    query    = parsed.get("query", "") or ""

    if not cat_id and cat_slug:
        cat_id = resolve_category_id(cat_slug)
    if cat_id:
        params.append(f"categories[]={cat_id}")

    terms = []
    if not cat_id and cat_slug:
        fa_name = resolve_category_query(cat_slug)
        if fa_name:
            terms.append(fa_name)
    if brand:
        terms.append(brand)
    if query:
        terms.append(query)

    search_term = " ".join(terms).strip()
    if search_term:
        params.append(f"q={urllib.parse.quote(search_term)}")

    if not cat_id and not search_term:
        return None

    return base + "?" + "&".join(params)


# ── استخراج تصویر ─────────────────────────────────────────────────────────────
def extract_main_image(images: dict) -> str:
    if not images:
        return ""
    main = images.get("main") or {}
    url_field = main.get("url", [])
    if isinstance(url_field, list) and url_field:
        return clean_image_url(url_field[0])
    if isinstance(url_field, str) and url_field:
        return clean_image_url(url_field)
    for img in images.get("list", []) or []:
        u = img.get("url", [])
        if isinstance(u, list) and u:
            return clean_image_url(u[0])
        if isinstance(u, str) and u:
            return clean_image_url(u)
    return ""


def extract_all_images(images: dict) -> list:
    """همه تصاویر با کیفیت کامل (بدون resize)"""
    all_imgs = []
    if not images:
        return all_imgs

    main_img = extract_main_image(images)
    if main_img:
        all_imgs.append(main_img)

    for img in images.get("list", []) or []:
        u = img.get("url", [])
        img_url = ""
        if isinstance(u, list) and u:
            img_url = clean_image_url(u[0])
        elif isinstance(u, str) and u:
            img_url = clean_image_url(u)
        if img_url and img_url not in all_imgs:
            all_imgs.append(img_url)
    return all_imgs


# ── استخراج قیمت ──────────────────────────────────────────────────────────────
def extract_price(product: dict) -> dict:
    default_variant = product.get("default_variant") or {}
    price_info      = default_variant.get("price") or {}
    return {
        "selling_price":    price_info.get("selling_price", 0) or 0,
        "rrp_price":        price_info.get("rrp_price", 0) or 0,
        "discount_percent": price_info.get("discount_percent", 0) or 0,
        "status":           default_variant.get("status", ""),
        "seller":           (default_variant.get("seller") or {}).get("title", ""),
        "warranty":         (default_variant.get("warranty") or {}).get("title_fa", ""),
    }


# ── استخراج دسته‌بندی ──────────────────────────────────────────────────────────
def extract_category(product: dict) -> str:
    data_layer = product.get("data_layer") or {}
    for key in ["item_category5", "item_category4", "item_category3", "item_category2", "category"]:
        val = data_layer.get(key, "")
        if val:
            val = re.sub(r"^\[.*?,", "", val).strip("]").strip()
            return val
    return ""


# ── استخراج توضیحات کامل ─────────────────────────────────────────────────────
def extract_description(product: dict) -> str:
    """توضیحات از review.description"""
    review = product.get("review") or {}
    desc   = review.get("description", "") or ""
    if not desc:
        for er in product.get("expert_reviews") or []:
            text = er.get("body", "") or er.get("text", "") or ""
            if text:
                desc = text
                break
    return desc.strip()


# ── استخراج مشخصات فنی ───────────────────────────────────────────────────────
def extract_specifications(product: dict) -> dict:
    specs = {}
    for section in product.get("specifications") or []:
        section_title = section.get("title", "")
        for attr in section.get("attributes") or []:
            key    = attr.get("title", "")
            values = attr.get("values") or []
            if key and values:
                val = " / ".join(str(v).strip() for v in values if str(v).strip())
                full_key = f"{section_title} - {key}" if section_title else key
                specs[full_key] = val
    return specs


# ── استخراج متغیرها (variants) ───────────────────────────────────────────────
def extract_variants(product: dict) -> list:
    variants_data = []
    product_id    = product.get("id", "")

    for v in product.get("variants") or []:
        price_info = v.get("price") or {}

        color_title = ""
        color_hex   = ""
        for theme in v.get("themes") or []:
            if theme.get("is_main"):
                val = theme.get("value") or {}
                color_title = val.get("title", "")
                color_hex   = val.get("hex_code", "")
                break

        if not color_title:
            color_info  = v.get("color") or {}
            color_title = color_info.get("title", "")
            color_hex   = color_info.get("hex_code", "")

        selling = price_info.get("selling_price", 0) or 0
        rrp     = price_info.get("rrp_price", 0) or 0
        disc    = price_info.get("discount_percent", 0) or 0

        variants_data.append({
            "variant_id":       v.get("id", ""),
            "رنگ":              color_title,
            "کد رنگ":           color_hex,
            "قیمت (ریال)":      selling,
            "قیمت اصلی (ریال)": rrp,
            "درصد تخفیف":       disc,
            "وضعیت":            v.get("status", ""),
            "فروشنده":          (v.get("seller") or {}).get("title", ""),
            "گارانتی":          (v.get("warranty") or {}).get("title_fa", ""),
        })

    return variants_data


# ── اسکرپ یک محصول با API v2 (کامل) ─────────────────────────────────────────
def scrape_product(url: str, delay: float = 1.0) -> dict:
    product_id = extract_product_id(url)
    if not product_id:
        return {"error": f"شناسه محصول پیدا نشد در: {url}"}

    api_url = f"https://api.digikala.com/v2/product/{product_id}/"

    try:
        time.sleep(delay + random.uniform(0, 0.5))
        resp = requests.get(api_url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.HTTPError as e:
        return {"error": f"HTTP خطا: {str(e)}"}
    except requests.exceptions.RequestException as e:
        return {"error": f"خطای شبکه: {str(e)}"}

    try:
        product  = data["data"]["product"]
        price    = extract_price(product)
        images   = product.get("images") or {}
        all_imgs = extract_all_images(images)
        specs    = extract_specifications(product)
        variants = extract_variants(product)

        description = extract_description(product)

        brand_info = product.get("brand") or {}
        brand      = brand_info.get("title_fa") or brand_info.get("title_en", "")

        category = extract_category(product)
        if not category:
            cats = product.get("breadcrumb") or []
            if cats:
                category = cats[-1].get("title_fa", "")

        pros_cons = product.get("pros_and_cons") or {}
        pros = " / ".join([p.get("title", "") for p in pros_cons.get("pros") or []])
        cons = " / ".join([c.get("title", "") for c in pros_cons.get("cons") or []])

        variants_summary = ""
        if variants:
            parts = []
            for v in variants:
                if v["رنگ"] and v["قیمت (ریال)"]:
                    parts.append(f"{v['رنگ']}: {v['قیمت (ریال)']:,} ریال ({v['وضعیت']})")
            variants_summary = " | ".join(parts)

        result = {
            "عنوان":              product.get("title_fa", ""),
            "عنوان انگلیسی":      product.get("title_en", ""),
            "شناسه":              f"DKP-{product_id}",
            "برند":               brand,
            "دسته‌بندی":          category,
            "قیمت (ریال)":        price["selling_price"],
            "قیمت اصلی (ریال)":   price["rrp_price"],
            "درصد تخفیف":         price["discount_percent"],
            "فروشنده":            price["seller"],
            "گارانتی":            price["warranty"],
            "وضعیت موجودی":       price["status"],
            "توضیحات":            description,
            "مزایا":              pros,
            "معایب":              cons,
            "تصویر اصلی":         all_imgs[0] if all_imgs else "",
            "همه تصاویر":         " | ".join(all_imgs),
            "تعداد تصاویر":       len(all_imgs),
            "امتیاز":             (product.get("rating") or {}).get("rate", ""),
            "تعداد نظرات":        (product.get("rating") or {}).get("count", ""),
            "متغیرها":            variants_summary,
            "تعداد متغیرها":      len(variants),
            "لینک":               f"https://www.digikala.com/product/dkp-{product_id}/",
            "_variants_raw":      variants,
            "_specs_raw":         specs,
        }

        result.update(specs)
        return result

    except (KeyError, TypeError, IndexError) as e:
        return {"error": f"خطا در پردازش: {str(e)}"}


# ── پارس محصول از لیست (سریع - بدون v2) ──────────────────────────────────────
def parse_product_from_list(p: dict) -> dict:
    price    = extract_price(p)
    images   = p.get("images") or {}
    main_img = extract_main_image(images)
    all_imgs = extract_all_images(images)
    category = extract_category(p)
    pid      = p.get("id", "")

    url_data     = p.get("url") or {}
    uri          = url_data.get("uri", f"/product/dkp-{pid}/")
    product_link = f"https://www.digikala.com{uri}"

    return {
        "عنوان":              p.get("title_fa", ""),
        "عنوان انگلیسی":      p.get("title_en", ""),
        "شناسه":              f"DKP-{pid}",
        "برند":               (p.get("data_layer") or {}).get("brand", ""),
        "دسته‌بندی":          category,
        "قیمت (ریال)":        price["selling_price"],
        "قیمت اصلی (ریال)":   price["rrp_price"],
        "درصد تخفیف":         price["discount_percent"],
        "فروشنده":            price["seller"],
        "گارانتی":            price["warranty"],
        "وضعیت موجودی":       price["status"],
        "توضیحات":            "",
        "مزایا":              "",
        "معایب":              "",
        "تصویر اصلی":         main_img,
        "همه تصاویر":         " | ".join(all_imgs),
        "تعداد تصاویر":       len(all_imgs),
        "امتیاز":             (p.get("rating") or {}).get("rate", 0),
        "تعداد نظرات":        (p.get("rating") or {}).get("count", 0),
        "متغیرها":            "",
        "تعداد متغیرها":      0,
        "لینک":               product_link,
        "_variants_raw":      [],
        "_specs_raw":         {},
    }


# ── اسکرپ کامل یک محصول از لیست با v2 ───────────────────────────────────────
def enrich_product(basic: dict, delay: float = 1.0) -> dict:
    """دریافت اطلاعات کامل برای یک محصول از لیست"""
    pid = basic.get("شناسه", "").replace("DKP-", "")
    if not pid:
        return basic
    full = scrape_product(f"https://www.digikala.com/product/dkp-{pid}/", delay=delay)
    if "error" in full:
        return basic
    return full


# ── اسکرپ دسته‌بندی ───────────────────────────────────────────────────────────
def scrape_category(
    url: str,
    max_pages: int = 5,
    delay: float = 1.5,
    progress_callback=None,
    enrich: bool = False,
    enrich_delay: float = 0.5,
) -> list:
    parsed       = parse_digikala_search_url(url)
    all_products = []

    for page in range(1, max_pages + 1):
        if progress_callback:
            progress_callback(page, max_pages, len(all_products))

        api_url = build_api_url(parsed, page)
        if not api_url:
            break

        try:
            time.sleep(delay + random.uniform(0, 0.5))
            resp = requests.get(api_url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except requests.exceptions.RequestException:
            break

        products_raw = data.get("data", {}).get("products", []) or []
        if not products_raw:
            break

        for p in products_raw:
            try:
                basic = parse_product_from_list(p)
                if enrich:
                    basic = enrich_product(basic, delay=enrich_delay)
                all_products.append(basic)
            except Exception:
                continue

    return all_products

def scrape_by_search(query: str, max_pages: int = 3, delay: float = 1.5, progress_callback=None) -> list:
    return scrape_category(query, max_pages, delay, progress_callback)