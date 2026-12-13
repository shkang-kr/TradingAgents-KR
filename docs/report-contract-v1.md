# 구조화 보고서 계약 v1

> 이 문서는 과거 schema v1의 의미를 그대로 기록합니다. 현재 판정 대시보드와 보고서 생성 gate를 포함한 계약은 [리서치 판정 및 구조화 보고서 계약 v2](report-contract-v2.md)를 따릅니다.

TradingAgents-KR Web v1.0은 승인된 분석 결과를 자유 형식 Markdown이나 HTML로 표시하지 않습니다. 엔진이 `schema_version: 1` 구조를 만들고 검증한 뒤, 브라우저와 PDF가 같은 필드와 같은 출처 목록을 정해진 순서로 렌더링합니다.

## 분석 유형과 보고서 형식

| API `analysis_type` | 화면 선택 | 보고서 형식 |
| --- | --- | --- |
| `report` | 리포트 만들기 | 형식 A, 1페이지 증권사 리서치 보고서 본문 |
| `comprehensive` | 종합 분석 | 형식 C, 기업 심층 분석 |

형식 B는 지원하지 않습니다. `analysis_type`과 형식이 다르거나 알 수 없는 형식이면 계약 검증을 통과하지 못합니다.

## 공통 최상위 구조

승인 실행의 schema-v1 이벤트 봉투에는 다음 `turn.completed` 이벤트와 `report`가 포함됩니다. 인용이 있으면 `sources`도 포함됩니다.

```json
{
  "v": 1,
  "seq": 12,
  "ts": "2026-01-02T15:04:05.000Z",
  "session": "session-1",
  "turn": "turn-3",
  "event": {
    "type": "turn.completed",
    "answer": "검증된 필드에서 만든 호환용 일반 텍스트",
    "report": {
      "schema_version": 1,
      "format": "A",
      "metadata": {
        "company": "NVIDIA",
        "ticker": "NVDA",
        "report_date": "2026-01-02",
        "verified_model": "openai.gpt-5"
      },
      "sections": {
        "key_metrics": [
          {"label": "매출 성장률", "value": "12% [1]", "unavailable": false}
        ],
        "investment_thesis": [
          {"text": "검증된 자료에 따른 투자 논지입니다. [1]", "unavailable": false}
        ],
        "upside_factors": [
          {"text": "확인되지 않음: 내용이 제공되지 않음", "unavailable": true}
        ],
        "key_risks": [
          {"text": "검증된 자료에 따른 핵심 위험입니다. [1]", "unavailable": false}
        ]
      }
    },
    "sources": [
      {
        "n": 1,
        "id": "e1",
        "tool": "price_history",
        "label": "NVDA",
        "subject": "NVDA",
        "source": "제공자 또는 자료 식별자",
        "asOf": "2026-01-02"
      }
    ],
    "usage": {"inputTokens": 120, "outputTokens": 80},
    "durationMs": 2500
  }
}
```

`turn.completed`에는 토큰 집계인 `usage`와 처리 시간인 `durationMs`가 항상 포함됩니다. `report`의 최상위 필드는 `schema_version`, `format`, `metadata`, `sections`만 허용합니다. 화면과 PDF는 `answer`를 보고서 본문으로 사용하지 않고 `report`와 `sources`만 사용합니다. `report_date`와 `verified_model`은 모델이 주장한 값을 사용하지 않고 엔진이 실행 기준일과 사용자가 확인해 선택한 모델에서 넣습니다. 인용이 없으면 `sources` 필드는 생략될 수 있으며, 생략은 빈 배열과 같습니다.

## 메타데이터와 표시 순서

메타데이터의 고정 표시 순서는 다음과 같습니다.

1. `company`: 회사명. 문자열 또는 `null`
2. `ticker`: 티커. 문자열 또는 `null`
3. `report_date`: 기준일. ISO `YYYY-MM-DD`
4. `verified_model`: 연결 확인을 마친 선택 모델 ID

형식 A 화면과 두 형식의 PDF 머리말은 이 순서를 사용합니다. 형식 C 화면은 같은 메타데이터를 보고서 머리말에 표시한 뒤 아래 고정 본문 순서를 시작합니다.

## 형식 A: 리포트 만들기

`format`은 `A`이고 `sections`는 다음 네 필드만 이 순서대로 가집니다.

1. `key_metrics`: 핵심 지표
2. `investment_thesis`: 투자 논지
3. `upside_factors`: 상승 요인
4. `key_risks`: 핵심 위험

전체 렌더링 순서는 메타데이터, 위 네 섹션, 이벤트 최상위의 `sources`입니다. `sources`는 `report.sections`의 필드가 아닙니다.

`key_metrics` 항목은 다음 모양입니다.

```json
{"label": "매출 성장률", "value": "12% [1]", "unavailable": false}
```

나머지 섹션 항목은 다음 모양입니다.

```json
{"text": "검증된 자료에 따른 투자 논지입니다. [1]", "unavailable": false}
```

표지와 승인 범위 페이지를 끄면 형식 A 보고서 본문은 A4 한 페이지로 렌더링됩니다.

## 형식 C: 종합 분석

`format`은 `C`이고 `sections`는 다음 여덟 필드만 이 순서대로 가집니다.

1. `executive_summary`: 핵심 요약
2. `company_business_model`: 기업과 사업 모델
3. `industry_competition`: 산업 및 경쟁 구도
4. `results_financial_condition`: 실적 및 재무 상태
5. `valuation`: 밸류에이션
6. `price_technical_analysis`: 가격 및 기술적 분석
7. `catalysts_and_risks`: 촉매와 위험
8. `monitoring_indicators`: 모니터링 지표

전체 렌더링 순서는 위 여덟 섹션과 이벤트 최상위의 `sources`입니다. 공통 메타데이터는 형식 C 화면과 PDF의 보고서 머리말에 표시되지만 본문 섹션 키에는 포함되지 않습니다.

모든 본문 항목은 형식 A의 일반 섹션과 같은 `text` 및 `unavailable` 구조를 사용합니다.

## 확인 불가 값

모델 입력에서 회사명이나 티커가 없거나 빈 문자열이면 각각 `null`로 정규화합니다. 섹션 배열이 비었거나 항목의 `text`, 지표 `label`, 지표 `value`가 `null` 또는 빈 문자열이면 내용을 추측하지 않고 다음 상태를 만듭니다.

```json
{"text": "확인되지 않음: 내용이 제공되지 않음", "unavailable": true}
```

확인할 수 없는 핵심 지표는 `label` 또는 `value`에 `확인되지 않음: <이유>`를 넣고 `unavailable: true`로 표시합니다. 허용된 이유는 내용 미제공, 유효한 내용 미제공, 인용 형식 오류, 수치 근거 미확인입니다. 전체 모델 출력이 잘못된 JSON이거나 형식·필드 검증에 실패하면 완료 보고서를 만들지 않고 턴을 오류로 종료합니다. 브라우저와 PDF는 누락값을 새 내용으로 보완하지 않습니다.

## 인용과 출처 provenance

모델은 근거 식별자를 `[e1]`, `[e2]`처럼 작성합니다. 엔진은 승인 실행에서 수집한 `sources[].id`와 대조하고, 존재하는 근거만 해당 `sources[].n`의 `[1]`, `[2]` 형식으로 바꿉니다. 모델이 작성한 `[n]`, 존재하지 않거나 끝나지 않은 인용, 또는 출처에 없는 근거 식별자가 한 항목에 있으면 그 항목 전체를 `확인되지 않음: 인용 형식을 확인할 수 없음`으로 바꾸며 인용을 지운 뒤 주장을 남기지 않습니다. 검증된 최종 보고서에 원시 `[eN]`이 남아 있거나 존재하지 않는 `[n]`이 있으면 계약 위반입니다.

퍼센트, 배수(`x`, `×`), 통화, 억·조 단위 복합 금액, 수량 등 수치 주장은 같은 문장 또는 절의 검증된 인용이 필요합니다. 문장 끝 구두점 바로 뒤의 인용은 그 앞 문장을 뒷받침합니다. 호환을 위해 한 보고서 항목의 맨 끝에 있는 완전히 검증된 원시 근거 묶음은 그 항목 안의 수치 주장 전체를 뒷받침할 수 있지만, 모델 지침은 각 수치 문장 바로 뒤에 인용하도록 요구합니다. `1개월 수익률` 같은 기간 이름 자체는 수치 주장으로 보지 않으며, `2025년 4분기 12.5% [e1]`처럼 기간과 값이 함께 있는 항목은 값의 인용을 검증합니다.

화면과 PDF는 같은 `sources` 배열과 source provenance를 사용하며 각 출처를 다음 순서로 표시합니다. 이벤트 경계에서는 `n`, `id`, `tool`, `label`, `source`가 필수이고 `subject`, `asOf`는 선택입니다. 선택 값이 없으면 화면과 PDF에 `확인되지 않음: 내용이 제공되지 않음`을 표시합니다.

1. `[n]`
2. `label`(자료)
3. `subject`(대상 또는 자료 내부 식별자, 없으면 명시적 확인 불가 이유)
4. `tool`(도구)
5. `source`(원문 또는 제공자 식별자)
6. `asOf`(기준일)

이벤트의 `sources`가 빈 배열이면 인용 번호를 만들지 않으며, 화면과 PDF의 마지막 출처 영역에는 `출처 없음`을 표시합니다.

`source` 값은 링크로 열지 않습니다. 회사명, 티커, 모델 응답, 섹션 텍스트와 모든 출처 값은 신뢰하지 않는 일반 텍스트입니다. 브라우저는 `textContent`로, PDF는 HTML 이스케이프 후 ReportLab 문단으로 출력합니다.

## API와 턴 상태

- `POST /api/research`는 `analysis_type`으로 `report` 또는 `comprehensive`만 받습니다.
- 계획 작성과 수정 단계는 일반 한국어 계획을 전달하며 보고서를 만들지 않습니다.
- 승인 실행의 `turn.completed`는 엔진의 최종 `done` 프레임, 구조화 보고서 검증, 모든 에이전트·도구의 종결 상태를 확인한 뒤에만 브라우저에 전달합니다.
- 승인된 계획 단계는 `pending`, `active`, `done`, `skipped` 상태를 유지합니다. 완료 시점에도 남은 `pending` 또는 `active` 단계는 `skipped`와 `완료 확인되지 않음` 이유로 표시하며, 최종 화면에서도 진행 내역을 숨기지 않습니다.
- 승인 실행이 완료되어 계약 검증을 통과한 현재 턴만 PDF를 만들 수 있습니다.
- 후속 질문을 시작하면 이전 턴의 `report`, `sources`, 진행 표시와 PDF 가능 상태를 즉시 지웁니다.
- 후속 질문은 같은 엔진 세션과 처음 선택한 `analysis_type`을 유지하지만, 새 계획 승인 전에는 이전 보고서를 다시 사용하지 않습니다.
