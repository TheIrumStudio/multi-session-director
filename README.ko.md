# Multi-Session Director

한 코드베이스에서 여러 코딩 에이전트 세션을 돌릴 때, 서로 부딪히거나 일을 잃거나 토큰을 낭비하지 않게 돕는 스킬입니다. Claude Code와 Codex에서 씁니다.

<img src="docs/demo.gif" alt="예제 실행: 흐릿한 작업 지시를 막고, 잊힌 기기 잠금을 넘겨받고, 빌드 로그를 줄이고, 한 세션의 파일만 커밋한다" width="100%">

에이전트에게 주는 것:

- **첫 질문**: 나눌 일인가? 한 세션, 보조 에이전트, 별도 세션 중 무엇이 나은지 나누는 비용까지 세어 정합니다.
- **짧은 틀**: 작업 지시와 인수인계 메모. 검사기가 흐릿한 지시, 같은 파일을 맡은 두 세션, 증거 없는 "끝났다"를 잡아냅니다.
- **잠금**: 에디터·에뮬레이터·포트처럼 한 번에 한 세션만 쓸 수 있는 것을 빌리고 돌려줍니다.
- **안전한 커밋**: 다른 세션도 고치고 있는 폴더에서 내 파일만 커밋합니다.
- **토큰 도구**: 늘 읽히는 파일의 크기와 중복, 큰 문서의 한 절만 읽기, 로그 줄이기, 완성한 기능 하나당 사용량의 전후 비교.

스크립트는 Python 3.10 이상만 있으면 됩니다. 에이전트를 시작하거나 푸시하거나 네트워크를 쓰지 않습니다. 토큰 도구는 내 컴퓨터의 세션 기록을 읽고 숫자, 모델 이름, 시각, 세션 id만 보여 줍니다.

## 설치

Claude Code:

```
/plugin marketplace add TheIrumStudio/multi-session-director
/plugin install multi-session-director@multi-session-director
```

Codex:

```
codex plugin marketplace add TheIrumStudio/multi-session-director
codex plugin add multi-session-director@multi-session-director
```

Gemini CLI:

```
gemini extensions install https://github.com/TheIrumStudio/multi-session-director
```

토큰 보고서는 Claude Code와 Codex 기록만 읽습니다. 나머지 도구는 어디서 쓰든 같습니다.

Agent Skills 형식을 읽는 다른 도구에서는 `skills/multi-session-director` 폴더를 그 도구의 스킬 폴더에 복사합니다.

이렇게 말해 보세요.

- "이 일은 세션 하나로 할까, 셋으로 나눌까? 작업 지시도 써 줘."
- "에이전트 세션이 토큰을 왜 이렇게 많이 쓰는지 찾아서 줄여 줘."
- "세션 둘이 에뮬레이터를 두고 자꾸 다퉈. 잠금을 만들어 줘."
- "끝난 세션들을 닫아도 돼?"

## 써 보기

```
python3 examples/tide-clock/walkthrough.py
```

새로 만든 작은 프로젝트의 임시 복사본에서 두 세션의 흐름을 재현합니다. 에이전트는 시작하지 않습니다. 작업 지시를 검사하고, 기기를 빌려주고, 잊힌 잠금을 회수하고, 증거 없는 "확인됨"을 막고, 다른 세션의 파일은 그대로 둔 채 한 세션의 파일만 커밋합니다.

## 스크립트

`skills/multi-session-director/scripts/`에 있고, 모두 `--help`가 있습니다.

| 스크립트 | 쓰임 | 쓰는 것 |
|---|---|---|
| `reslock.py` | 공용 자원 빌리고 돌려주기 | `.git` 안이나 정한 폴더의 잠금 파일 |
| `pathcommit.py` | 이름을 댄 파일이나 변경 묶음만 커밋 | `--commit`을 붙일 때만 커밋 |
| `notecheck.py` | 작업 지시·인수인계 검사, 여러 메모 요약 | 없음 |
| `contextsize.py` | 늘 읽히는 파일 크기, 중복, 절 목록 | 없음 |
| `quietrun.py` | 명령을 돌려 오류만 보여 주고 전체 로그는 보관 | 로그 파일 |
| `sessiontokens.py` | 토큰 보고·비교, 나누기 추정 | 없음 |
| `director_config.py` | 프로젝트 설정 검사·출력 | 없음 |

## 설정

`skills/multi-session-director/assets/config.json`을 프로젝트의 `.director/config.json`으로 복사하고 필요 없는 것은 지웁니다. 모델 등급, 자원, 메모 종류, 상태, 번역한 제목, 도구마다 늘 읽는 파일을 모두 설정으로 바꿀 수 있습니다. 항목마다 동작하는 예가 [Extending](skills/multi-session-director/references/extending.md)에 있습니다.

## 얼마나 줄어드나

프로젝트마다 달라서 비율을 내세우지 않습니다. 말할 수 있는 것은 이만큼입니다.

- **실제 프로젝트 하나, 한 달**: 개발자 한 명, 게임 하나, Claude Code, 2026-11-22부터 2026-12-22까지를 `sessiontokens.py report`로 읽었습니다. 세션 1,855개와 보조 에이전트 517개가 요청 126,126건을 보냈습니다. 전체 입력의 98.1%가 캐시에서 다시 읽은 것이었습니다. 세션의 첫 요청은 중앙값 93,849토큰이었고, 그중 프로젝트의 `CLAUDE.md`는 약 2,300토큰(어림값)이었습니다. 보조 에이전트가 쓴 것은 전체의 4.9%였습니다. 컴퓨터 한 대의 기록이며 절감 수치가 아닙니다.
- **실제 로그**: `quietrun.py --read`는 그 프로젝트의 Unity 에디터 로그 36,384,497자 가운데 7,486자만 출력했습니다.
- **예제 파일로 잰 것**: `quietrun.py`는 예제 빌드 로그 41,018자 가운데 745자만 출력했고 오류 두 건은 모두 남았습니다. 도구가 하는 일을 보여 줄 뿐, 절감 약속이 아닙니다.
- **계산**: [splitting.md](skills/multi-session-director/references/splitting.md)의 지어낸 값으로는, 짧은 일을 나누면 입력이 44% 늘고 긴 일을 나누면 36% 줄었습니다. 나눈다고 늘 싸지 않습니다.
- **내 프로젝트**: `sessiontokens.py compare`로 습관을 바꾸기 전과 후를 완성한 기능 하나당 사용량으로 비교합니다.

`examples/`의 세션 기록은 지어낸 것이라 그 숫자는 성과가 아닙니다.

## 다른 도구와의 차이

Claude Code의 [에이전트 팀](https://code.claude.com/docs/en/agent-teams)(실험 기능)은 리더와 팀원에게 공용 할 일 목록과 메시지를 줍니다. worktree 작업 흐름이나 파일 맡기를 다루는 공개 플러그인도 있습니다. [ccusage](https://github.com/ryoppippi/ccusage)는 날짜별 사용량과 비용을, [Token Shield](https://github.com/khalilmaaouni/token-shield)는 캐시·압축 같은 Claude Code 세션 안의 습관을 다룹니다. 이 플러그인은 두 도구 모두에서 **세션과 세션 사이**를 맡습니다. 나눌지, 무엇을 알려 줄지, 기기를 누가 쥐는지, 무엇이 '끝'인지, 기능 하나에 얼마가 들었는지입니다. 함께 써도 되고, 어느 쪽 코드도 가져오지 않았습니다.

## 한계

- 잠금은 모든 세션이 이 도구를 쓸 때만 통합니다. macOS·Linux의 로컬 디스크용이며 Windows는 WSL이 필요합니다.
- Codex의 작업 폴더 샌드박스에서는 `.git`이 읽기 전용입니다. `lock_dir`를 정하고 커밋은 승인해 주세요. [도구별 안내](skills/multi-session-director/references/hosts.md)
- `pathcommit.py`는 git 2.36 이상이 필요합니다.
- `contextsize.py`의 토큰 수는 어림값이라 `~`를 붙입니다.
- 세션 기록의 형식은 공개된 규격이 아니어서 바뀔 수 있습니다.
- 시험한 것과 못 한 것은 [evals/RESULTS.md](evals/RESULTS.md)에 있습니다.

## 시험

```
python3 -m unittest discover -s tests
```

MIT 라이선스. English: [README.md](README.md)
