# ScoreForge AI (Smart Score)

음원을 분석해 악보를 만들고 관리하고 사용하는 앱입니다. 구조와 규칙은 `전체구조안내서.md`와 `AGENTS.md`에 있습니다.

지금은 2단계까지 만들었습니다.

- 1단계: 음원을 올리면 6개 악기로 나누고, BPM·박자·조성·코드를 찾고, 웹 믹서에서 6개를 함께 재생합니다.
- 2단계: 악기별 연주를 미디로 바꾸고, 악보와 타브를 PDF·Guitar Pro·MusicXML 파일로 내보냅니다.

## 처음 한 번만: 설치 (맥)

필요한 것: Python 3.12, Node.js 20.9 이상, git, Xcode 명령줄 도구, MuseScore 4(PDF 악보용. `brew install --cask musescore`).

터미널에 한 줄씩 붙여 넣습니다.

```bash
cd ~/Dev/"Smart Score"/backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install --no-deps basic-pitch==0.4.0

cd ../frontend
npm install
npm run build
```

`basic-pitch`는 꼭 `--no-deps`를 붙여 따로 설치합니다. 이 프로그램이 요구하는 `tensorflow-macos`가 Python 3.12용으로 나오지 않기 때문입니다. 실제로는 함께 들어 있는 ONNX 모델만 쓰므로 없어도 됩니다. 그래서 `pip check`가 `basic-pitch`에 대해 경고를 내는 것은 정상입니다.

MuseScore를 다른 곳에 설치했다면 환경 변수 `SCOREFORGE_MUSESCORE`에 실행 파일 위치를 적습니다. MuseScore가 없으면 PDF만 만들지 못하고 나머지는 됩니다.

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

7. 믹서가 열린 뒤 미디와 악보를 이어서 만듭니다. **내보내기**를 누르면 진행률이 보이고, 끝나면 파일 단추가 나옵니다.
   시험곡은 약 8초, 2분 13초 곡은 약 40초 걸립니다. 만드는 동안에도 재생할 수 있습니다.
8. 단추를 누르면 파일이 내려받아집니다. 악기 소리가 없는 트랙은 단추가 꺼지고 이유가 보입니다. 시험곡에서는 보컬과 기타가 그렇습니다.
9. 1단계에서 올린 곡은 **내보내기** 안의 **미디와 악보 만들기**를 누릅니다. **다시 만들기**를 누르면 새로 만듭니다.
10. `.mid`와 `.musicxml`, `.gp5`는 MuseScore에서 열어 볼 수 있습니다. `.gp5`의 한글 곡 제목은 MuseScore에서 깨져 보입니다(트랙 이름은 정상).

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

2단계 완료 조건은 `backend/tests/test_transcription.py`와 `test_export.py`가 검사합니다. 정답을 아는 소리를 만들어 기타 벤딩, 피아노 페달(CC64), 드럼 번호(GM)가 미디에 들어가는지 확인하고, 그런 연주가 없는 소리에서는 들어가지 않는지도 확인합니다.

## 윈도우

CUDA를 자동으로 찾는 코드는 있지만 **실제 기기에서 확인하지 않았습니다.** madmom을 설치하려면 C++ 빌드 도구가 필요하고, CUDA를 쓰려면 CUDA용 torch를 따로 설치해야 합니다.
