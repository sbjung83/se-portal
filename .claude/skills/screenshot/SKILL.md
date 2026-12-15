---
name: screenshot
description: SE Portal 화면을 실제 브라우저(Chromium)로 열어 캡처한다 — 화면 점검(tests_ui)과 같은 임시 서버(빈 DB + 샘플 데이터, 운영 데이터 없음)를 쓴다. 화면·창·탭을 고친 뒤 보고 전에 확인할 때 쓴다.
---
# 화면 캡처

운영 DB·`secret.key` 를 복사하지 않는다. `tests_ui/test_screens.py` 의 fixture(`page` — 임시 서버·로그인·샘플 데이터)를 그대로 빌려 쓴다.

1. 브라우저 venv: 운영 venv 에는 playwright 를 넣지 않는다. 따로 만든 venv 를 쓴다(이미 있으면 그대로).
   ```bash
   python3.11 -m venv <venv>
   <venv>/bin/pip install -r requirements.txt -r requirements-ui.txt
   <venv>/bin/python -m playwright install chromium     # 브라우저는 /root/.cache/ms-playwright 에 있음
   ```
2. 견본 `shot_template.py`(이 폴더)를 스크래치패드에 복사해 `test_zz_shot` 안에서 열 화면·창을 고친다. 화면은 `_navTo('페이지')`, 창은 해당 함수(`openEntry(id)` 등), 샘플 id 는 `page.info`(`site`·`entry` 등).
3. 실행 (`-k zz_shot` 로 견본만 — 빼면 화면 점검 전체가 같이 돈다):
   ```bash
   cd /opt/se-portal && <venv>/bin/python -m pytest -q -p no:cacheprovider <스크래치패드>/shot.py --rootdir=/opt/se-portal -k zz_shot
   ```
4. 찍은 PNG 를 Read 로 열어 본다. "찍혔다"가 아니라 기존 화면과 선·색·글자 크기·버튼 위치가 같은지, 쓸데없는 요소가 없는지 따진다. 비슷한 기존 화면도 함께 찍어 나란히 비교한다.
5. 조작(끌기·저장)을 확인할 때는 사용자가 쓰는 순서대로 이어서 하고 단계마다 API 로 저장값을 다시 읽는다.

새 화면·탭·창이면 캡처와 별도로 `tests_ui/test_screens.py` 에 점검 시험도 넣는다.
