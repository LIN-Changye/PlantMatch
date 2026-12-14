# PlantMatch 香港室內盆栽資料來源

適用於 IERG4230 的 `software_handoff/data/plant_database.csv`。查閱日期統一為 **2026-12-03（香港）**。20 條記錄涵蓋 6 種廚房香草、3 種可在明亮窗邊或補光環境嘗試的葉菜，以及 11 種觀賞盆栽。名單按香港家居用途、地方栽培資料和窗位差異選取。當地需求以這些用途代表，沒有使用銷量或普及率排名。

## 如何使用 CSV

檔案採 UTF-8（含 BOM）。Excel 可直接開啟，Python 可用 `encoding="utf-8-sig"`。表頭為英文，顯示名稱採香港繁體中文。多值以 `|` 分隔；並列光照可以擇一。缺值以空單元格儲存，讀入後當作缺失。下表列出各組欄位的用途。

| 欄位 | 定義及用法 |
|---|---|
| `plant_id`、`name_zh_hk`、`name_en`、`scientific_name`、`category` | 每條記錄以固定英文 ID 識別；學名保留必要的品種或栽培群。三類為 herb、leafy_green、ornamental。 |
| `temp_preference` | 溫度文字摘要。cool 喜涼、mild 溫和、room 一般室溫、cool_to_room 涼至一般室溫、warm 喜暖。類名不自行換算為度數。 |
| `temp_growth_min_c`、`temp_growth_max_c` | 明確發表的生長適溫上下限（°C），限對應品種及階段。持續偏離可提示適配度較低。 |
| `temp_day_target_c`、`temp_night_target_c` | 來源另列的日間／夜間參考點（°C）。例如 O1 的 75°F 日間和 65°F 夜間換算為 23.9°C 和 18.3°C，保留一位小數。分別對照日夜讀數；切勿把兩點當作日均適溫上下限。 |
| `light_options` | 成株可用的窗光類別。low_indirect、medium_indirect、bright_indirect 對應低、中、明亮散射光；part_sun 為一天中部分時間有日照；sunny 為有明顯直接日照的明亮窗位。實際補光需考慮燈種與時長。 |
| `soil_water_rule` | evenly_moist 保持均勻微潤；surface_dry 待表土乾再澆；partly_dry 待盆土進一步變乾再澆；moderate 表示只查到中等水分需求，需手查盆土。均以盆底排水通暢為前提。 |
| `air_humidity_preference` | ordinary_indoor 為一般室內濕度；prefers_humid 喜濕潤空氣；avoid_dry_air 避開持續乾風；dry_air_tolerant 能耐乾燥；prefers_drier_air 偏好較乾空氣；avoid_hot_humid 提醒同時高溫高濕；humid_tolerant 表示可耐濕熱。耐受類別不應鼓勵刻意加濕或抽濕。 |
| `hk_start_window` | 香港自然季節下的播種或開始繁殖提示。spring、autumn、winter 為春秋冬；apr_sep 為 4–9 月（含兩端）；spring_preferred_year_round_possible 表示春季優先、合適時全年可種；indoor_established 表示從成株入手並跳過播期評分，香港繁殖月份未收錄。 |
| `propagation` | seed 播種、stem_cutting 莖插、leaf_cutting 葉插、division 分株、plantlet 取小苗另栽、spore 孢子。孢子一欄記錄生物學方法，家居入門可直接選盆苗。 |
| `care_note_zh`、`reference_id` | 中文提示供介面顯示。來源以 ID 對應下方目錄，各植物的欄位依據見逐項備註。 |

### 與感測數據配合

- 用近十天同一窗位的有效 `temperature_c` 比較有文獻依據的適溫。若只有定性溫度，保留文字提示；有日夜參考點時，按香港當地時間分段比較。
- O1 的散射光類別可用於解讀 BH1750 白天在葉面高度的 `light_lux`。表 3 定義低光約 269–807 lux，中光約 807–2,153 lux，明亮散射光高於約 2,153 lux。換算採 1 foot-candle ≈ 10.764 lux，邊界四捨五入。O1 的日照類別另要求每日至少 4 小時直射。此時長限 O1 的觀賞植物；食用作物沿用各自來源的日照描述。單次峰值無法區分直射和明亮散射光，宜結合白天持續時長、窗位觀察及 `lamp_status`。日累積 lux·h 的單位與即時 lux 不同，兩者不可直接比較。
- 用 `humidity_pct` 輔助判讀空氣乾濕。用 `soil_relative_pct` 看同盆、同介質校準後的乾濕趨勢，並用觸摸表土核對。選種前若尚無代表性盆土，略過土壤評分。沒有可靠的品種專屬探頭百分比，故只輸出澆水規則。
- 來源或採樣缺失的維度略過並顯示資料覆蓋情況。播種季節僅作自然窗光下開種的提示。施肥建議只可結合栽培階段或日程，不從上述讀數判斷缺肥。

## 逐株依據與缺失值

O1 代碼按光照／溫度／空氣濕度／澆水順序記錄，可直接對照原表。溫度空欄表示該類數值未採錄；空氣濕度空欄表示缺乏足夠明確的物種偏好。不同品種或來源只提供定性描述時，保留其原有精度。

| plant_id | 欄位依據、轉換或適用限制 |
|---|---|
| `spearmint` | HK2 為薄荷屬指引，採綠薄荷作食用代表。HK1 的秋季為開種提示。HK2 記載高溫與高濕同時出現會抑制生長。 |
| `rosemary` | HK2 明列春、秋可插枝，比 HK1 的秋季播種提示更貼合所選的扦插方式。 |
| `sweet_basil` | HK1 建議春播，HK2 指香港可全年栽種。保留春季優先及條件合適時全年可種兩層意思。 |
| `oakleaf_lettuce` | HK3 的 11–18°C 只適用於橡葉生菜。HK4 補光照，V1 補分批採葉；空氣偏乾和根部微潤可以同時成立。 |
| `golden_pothos` | O1 黃金葛 L/T/H/W = 2–4/2/2/2。HK6 補本地盆栽護理，P1 補莖插。 |
| `coriander` | HK1 供香港秋播。H3 供喜涼、日照與播種，H4 補充室內可接受部分日照，H2 供根部水分。 |
| `common_thyme` | HK2 的百里香適溫 20–25°C，並明列春秋可播種或扦插。夏季遮烈日與成株需要充足光線須一併考慮。 |
| `oregano` | HK2 指牛至的栽培與繁殖可參照百里香。沿用定性規則，未將百里香的數字移作牛至實測適溫。秋季取自 HK1。 |
| `yellow_leaf_pak_choi` | HK5 第一個品種欄給出 4–9 月及 20–30°C。光照、盆土微潤取自 V2 白菜群指引。 |
| `choy_sum_45d` | HK5 第二個品種欄給出 4–9 月、20–30°C 及採花莖階段。V3 區分幼株和成株光照。 |
| `snake_plant` | O1 用舊屬名 Sansevieria，取 ‘Laurentii’ 行 2–4/2/3/2–3。澆水按 O2 的乾後再澆；低濕類僅表示能耐乾燥空氣。 |
| `spider_plant` | O1 取 ‘Vittatum’ 行 2–3/2/2/1。此水分對應旺盛生長期，HK6 補冬季減水，P1 補走莖小苗。 |
| `birds_nest_fern` | O3 的 60–70°F 換算為 15.6–21.1°C。HK6 的冬季最低溫屬另一用途，未併入適溫。 |
| `parlour_palm` | O1 袖珍椰子 3–4/2/2/2。HK6 補冬季減水，O4 供種子繁殖。 |
| `african_violet` | O1 的 Saintpaulia hybrids 行 2–3/2/2/1，指園藝雜交非洲紫羅蘭。HK6 補光照及避免弄濕葉片，P1 供葉插。 |
| `ripple_peperomia` | O1 皺葉椒草 2–3/2/2/2。HK6 提醒冬季少水，O5 供葉插。 |
| `florists_kalanchoe` | O1 長壽花 1–2/2/2/2。HK6 供本地養護，P1 供莖插。表內光照只描述生長，不預測開花時間。 |
| `nerve_plant` | O1 用舊名 Fittonia verschaffeltii，列 2–3/2/1/1。O6 對濕度描述較寬，故保留避免乾風的定性提示，未設最低 RH。 |
| `english_ivy` | O1 常春藤 2–3/1–2/2/2。原表容許兩種晝夜設定，數值欄留空。HK6 特別提醒避免長期乾風。 |
| `peace_lily` | O1 的 ‘Mauna Loa’ 行 2–3/2/2/1，適用於此園藝品種。P1 供分株。 |

## 來源目錄

每項均附源文要點的中文轉述。最後一欄列出實際引用該來源的記錄。

| ID | 原始來源 | 原文要點 | 對應植物 |
|---|---|---|---|
| HK1 | [香港大學 · Urban Edible Spaces — Start to Grow](https://www.holisticurbanfarming.hku.hk/urbanediblespaces-start-to-grow) | 香草表列本地開種季節。羅勒偏暖，地中海香草對排水及濕熱較敏感。 | 綠薄荷、迷迭香、甜羅勒、芫荽（香菜）、百里香、牛至 |
| HK2 | [香港漁農自然護理署 · 有機香草栽培（二）](https://www.afcd.gov.hk/tc_chi/agriculture/agr_orgfarm/agr_of_info/files/13_growing_herbs_ii.pdf) | 查百里香、羅勒、迷迭香、牛至、薄荷各節。分項列出生長環境、繁殖和本地越夏處理；牛至的栽培引述百里香。同屬指引不當作每個品種的實測數據。 | 綠薄荷、迷迭香、甜羅勒、百里香、牛至 |
| HK3 | [香港漁農自然護理署 · 彩色椰菜花及橡葉生菜](https://www.afcd.gov.hk/tc_chi/agriculture/agr_useful/agr_useful_spe/Colored_Cauliflower_and_Oak_Leaf_Lettuce_Cult.html) | 取橡葉生菜一欄的適溫、秋冬栽培和根系保水要求。 | 橡葉生菜 |
| HK4 | [香港漁農自然護理署 · 橡葉生菜的生長條件（PDF，第 20 頁）](https://www.afcd.gov.hk/english/agriculture/agr_useful/agr_useful_spe/files/common/colored_cauliflower_lettuce.pdf#page=20) | 同一品種喜充足光照，遇高溫易抽薹。 | 橡葉生菜 |
| HK5 | [香港漁農自然護理署 · 黃葉白菜、四九菜心（45天油青菜心）及有稜絲瓜](https://www.afcd.gov.hk/tc_chi/agriculture/agr_useful/agr_useful_spe/white_cabbage_chinese_cabbage_silky_gourd_cult.html) | 取前兩欄的香港播期、適溫、耐濕熱、直播或育苗，以及各自採收階段。 | 黃葉白菜、四九菜心（約45天型） |
| HK6 | [香港房屋委員會 · 室內植物的護理](https://www.housingauthority.gov.hk/mini-site/greenliving/tc/common/care-of-house-plants.html) | 香港家居常見盆栽的選種和護理依據，包括吊蘭、非洲紫羅蘭、常春藤、雀巢芒、迷你椰子、綠蘿、皺葉椒草及長壽花。 | 黃金葛（綠蘿）、銀心吊蘭、巢蕨（雀巢芒）、袖珍椰子、非洲紫羅蘭、皺葉椒草、長壽花、常春藤 |
| H1 | [Iowa State University Extension · Can I grow herbs indoors over the winter?](https://yardandgarden.extension.iastate.edu/faq/can-i-grow-herbs-indoors-over-winter) | 室內香草需要有日照的窗口。薄荷較能適應日照短的位置，迷迭香、百里香在光線不足時可能需要補光。 | 綠薄荷、迷迭香、甜羅勒、百里香、牛至 |
| H2 | [University of Maryland Extension · Growing Vegetables in Containers and Salad Tables](https://extension.umd.edu/resource/growing-vegetables-containers-and-salad-tables) | 容器香草分兩組。羅勒、薄荷、芫荽需要較穩定的根部水分，迷迭香、百里香、牛至可在兩次澆水之間乾一些。 | 綠薄荷、迷迭香、甜羅勒、芫荽（香菜）、百里香、牛至 |
| H3 | [Utah State University Extension · Cilantro/Coriander in the Garden](https://extension.usu.edu/yardandgarden/research/cilantro-coriander-in-the-garden) | 芫荽屬涼季香草，可用種子栽培，喜光及排水良好。採葉時須留意抽薹。 | 芫荽（香菜） |
| H4 | [Penn State Extension · Growing Herbs Indoors](https://extension.psu.edu/growing-herbs-indoors) | 芫荽可接受部分日照，可用作室內窗位的次選光照類別。 | 芫荽（香菜） |
| V1 | [University of Minnesota Extension · Growing lettuce, endive and radicchio in home gardens](https://extension.umn.edu/garden-and-home/yard-and-garden/gardening-in-minnesota/growing-lettuce-endive-and-radicchio) | 散葉生菜可播種並逐葉採收，缺水會影響品質。本文的美國播期未套用於香港。 | 橡葉生菜 |
| V2 | [NC State Extension · Brassica rapa (Chinensis Group)](https://plants.ces.ncsu.edu/plants/brassica-rapa-chinensis-group/) | 白菜可在全日照或半日照生長，土壤宜濕潤且排水良好。用作黃葉白菜的群級補充。 | 黃葉白菜 |
| V3 | [Singapore NParks · Brassica rapa Caisin Group](https://www.nparks.gov.sg/florafaunaweb/flora/5/9/5950) | 菜心成株喜全日照和中等水分，幼株可輕度遮陰，忌積水。 | 四九菜心（約45天型） |
| O1 | [University of Georgia Extension · Growing Indoor Plants with Success，Table 3](https://fieldreport.caes.uga.edu/publications/B1318/growing-indoor-plants-with-success/) | 表 3 按生長期的室內植物列出光、晝夜溫度、空氣濕度和澆水類別。下表列出對應品種及原文代碼。 | 黃金葛（綠蘿）、金邊虎尾蘭、銀心吊蘭、袖珍椰子、非洲紫羅蘭、皺葉椒草、長壽花、網紋草、常春藤、白鶴芋 |
| O2 | [NC State Extension · Dracaena trifasciata](https://plants.ces.ncsu.edu/plants/dracaena-trifasciata/) | 虎尾蘭須排水良好，兩次澆水間讓介質變乾，可分株。 | 金邊虎尾蘭 |
| O3 | [NC State Extension · Asplenium nidus](https://plants.ces.ncsu.edu/plants/asplenium-nidus/) | 巢蕨喜微潤、多孔的介質和明亮遮光環境。條目給出室內適溫 60–70°F，並記載孢子繁殖。 | 巢蕨（雀巢芒） |
| O4 | [Royal Horticultural Society · Chamaedorea elegans](https://www.rhs.org.uk/plants/29185/chamaedorea-elegans/details) | 袖珍椰子可種子繁殖。頁內的播種溫度只適用於發芽。 | 袖珍椰子 |
| O5 | [NC State Extension · Peperomia caperata](https://plants.ces.ncsu.edu/plants/peperomia-caperata/) | 皺葉椒草可用葉插或莖插，庫內收錄葉插。 | 皺葉椒草 |
| O6 | [NC State Extension · Fittonia albivenis](https://plants.ces.ncsu.edu/plants/fittonia-albivenis/common-name/silver-threads/) | 網紋草可莖插，缺水會下垂。此頁描述中等濕度，與 O1 的高濕分類有差異。 | 網紋草 |
| P1 | [Iowa State University Extension · Propagating Houseplants](https://yardandgarden.extension.iastate.edu/how-to/propagating-houseplants) | 按兩個物種表核對莖插、葉插、分株及走莖小苗的適用植物。 | 黃金葛（綠蘿）、銀心吊蘭、非洲紫羅蘭、長壽花、常春藤、白鶴芋 |
