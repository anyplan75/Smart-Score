# ScoreForge AI (Smart Score)

음원을 분석해 악보를 만들고 관리하고 사용하는 앱입니다. 구조와 규칙은 `전체구조안내서.md`와 `AGENTS.md`에 있습니다.

지금은 1단계입니다. 음원을 올리면 6개 악기로 나누고, BPM·박자·조성·코드를 찾고, 웹 믹서에서 6개를 함께 재생합니다.

## 처음 한 번만: 설치 (맥)

필요한 것: Python 3.12, Node.js 20.9 이상, git, Xcode 명령줄 도구.

터미널에 한 줄씩 붙여 넣습니다.

```bash
cd ~/Dev/"Smart Score"/backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd ../frontend
npm install
npm run build
```

## 켜기

터미널 창을 두 개 엽니다.

첫 번째 창 (분석 서버)

```bash
cd ~/Dev/"Smart Score"/backend
.venv/bin/python -m app
```

두 번째 창 (웹 화면)

```bash
cd ~/Dev/"Smart Score"/frontend
npm start
```

브라우저에서 http://127.0.0.1:3710 을 엽니다. 끌 때는 두 창에서 `Control + C`를 누릅니다.

## 직접 확인하기

1. **시험용 곡 만들기** (정답을 아는 저작권 걱정 없는 곡: 120 BPM, 4/4, C 장조, 코드 C-G-Am-F)

   ```bash
   cd ~/Dev/"Smart Score"/backend
   .venv/bin/python scripts/make_sample.py ~/Desktop
   ```

2. 화면에서 **음원 올리기**를 누르고 바탕화면의 `시험곡.mp3`(또는 `.wav`, `.flac`)를 고릅니다.
   처음 한 번은 분리 모델(약 52MB)을 내려받느라 더 걸립니다. 그 뒤로 33초 곡은 약 20초 걸립니다(맥미니 M1).
3. 진행률이 끝나면 믹서가 열립니다. 위쪽에 BPM 120, 박자 4/4, 조성 C 장조가 보이면 맞습니다.
4. **재생**을 누르거나 스페이스바를 누릅니다. 6개 파형과 레벨 미터가 함께 움직입니다.
5. **음소거**를 누르면 그 트랙만 꺼지고, **솔로**를 누르면 그 트랙만 들립니다. 둘 다 켜면 음소거가 이깁니다.
6. 페이더를 끌면 음량이 바뀌고, 파형을 누르면 그 위치로 갑니다.

올린 곡과 결과는 `data/` 폴더에만 저장되고 깃허브에는 올라가지 않습니다.

## 자동 검사

```bash
cd ~/Dev/"Smart Score"/backend
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/ruff check .

cd ../frontend
npm test && npm run typecheck && npm run lint && npm run build
```

## 윈도우

CUDA를 자동으로 찾는 코드는 있지만 **실제 기기에서 확인하지 않았습니다.** madmom을 설치하려면 C++ 빌드 도구가 필요하고, CUDA를 쓰려면 CUDA용 torch를 따로 설치해야 합니다.
