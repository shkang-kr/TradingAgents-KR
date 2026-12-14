# 리서치 판정 및 구조화 보고서 계약 v2

TradingAgents-KR Web v1.0은 모델이 만든 조사 결과를 바로 보고서로 표시하지 않습니다. 엔진과 Python 경계가 같은 구조화 payload를 검증하고, 사용자가 판정 대시보드를 확인한 뒤 보고서 생성을 명시적으로 요청해야 화면과 PDF가 열립니다.

이 문서에서 `APPROVED`는 개발 과정의 독립 코드 검토가 변경 사항을 승인했다는 뜻입니다. 개별 조사 결과가 모두 채택되었다는 뜻이 아닙니다. 조사 계획의 실행 상태와 조사 결과의 평가 판정은 서로 다른 정보입니다.

- **계획 실행 상태**: 실제 이벤트에서 파생한 승인·완료·실패·제한·건너뜀 기록입니다.
- **평가 판정**: 조사된 finding을 근거와 계약 규칙으로 검사한 `accepted`, `rejected`, `unverified` 결과입니다.
- 사용자가 말한 “조사자에 의해 거부된 계획”은 화면에서 **조사된 결과 중 평가 단계에서 거부된 항목**으로 표현합니다. 계획 실행 실패와 합치지 않으며, 거부한 평가 주체와 단계를 함께 표시합니다.

## 버전과 분석 유형

| 대상 | 버전 | 설명 |
| --- | --- | --- |
| 보고서 `report.schema_version` | `2` | 판정 정보와 계획 단계 연결을 포함한 형식 A/C 보고서 |
| 대시보드 `adjudication.schema_version` | `1` | 계획 실행 결과, finding 목록, 출처를 담는 검토 payload |

| API `analysis_type` | 화면 선택 | 보고서 형식 | 생성 버튼 |
| --- | --- | --- | --- |
| `report` | 리포트 만들기 | 형식 A | 리서치 보고서 생성 |
| `comprehensive` | 종합 분석 | 형식 C | 종합 보고서 생성 |

형식 B는 지원하지 않습니다. 형식 A와 C의 고정 섹션 순서는 v1과 같고, v2는 `one_line_summary`, `plan_execution`, finding 판정을 추가합니다.

## 보고서 schema v2

최상위 필드는 정확히 다음 여섯 개입니다.

```json
{
  "schema_version": 2,
  "metadata": {
    "company": "NVIDIA [2]",
    "ticker": "NVDA",
    "report_date": "2026-01-02",
    "verified_model": "openai.gpt-5"
  },
  "one_line_summary": {
    "text": "초기 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [1, 2]",
    "original_text": "초기 분석의 핵심 결론은 검증된 시장 자료와 공시 근거에 기반합니다. [e1, e2]",
    "disposition": "accepted",
    "reason": "근거와 인용 형식을 확인했습니다.",
    "actor": "계약 검증기",
    "stage": "근거 및 인용 평가",
    "source_ids": [
      "e1",
      "e2"
    ],
    "plan_step": "보고서 구성",
    "plan_step_id": "plan-step-4",
    "unavailable": false
  },
  "plan_execution": {
    "approved_plan": [
      {
        "id": "plan-step-1",
        "text": "시장 자료 수집"
      },
      {
        "id": "plan-step-2",
        "text": "공시와 재무 검토"
      },
      {
        "id": "plan-step-3",
        "text": "가치 평가"
      },
      {
        "id": "plan-step-4",
        "text": "보고서 구성"
      }
    ],
    "completed_steps": [
      {
        "plan_step_id": "plan-step-1",
        "plan_step": "시장 자료 수집",
        "detail": "시장 자료 수집",
        "reason": null,
        "actor": "조사 에이전트",
        "stage": "리서치 실행"
      },
      {
        "plan_step_id": "plan-step-2",
        "plan_step": "공시와 재무 검토",
        "detail": "공시와 재무 검토",
        "reason": null,
        "actor": "조사 에이전트",
        "stage": "리서치 실행"
      },
      {
        "plan_step_id": "plan-step-4",
        "plan_step": "보고서 구성",
        "detail": "보고서 구성",
        "reason": null,
        "actor": "조사 에이전트",
        "stage": "리서치 실행"
      }
    ],
    "failed_steps": [
      {
        "plan_step_id": "plan-step-1",
        "plan_step": "시장 자료 수집",
        "detail": "뉴스 검색",
        "reason": "조사 도구가 결과를 반환하지 못했습니다.",
        "actor": "조사 도구",
        "stage": "리서치 실행"
      }
    ],
    "capped_steps": [
      {
        "plan_step_id": "plan-step-2",
        "plan_step": "공시와 재무 검토",
        "detail": "Equity Research",
        "reason": "실행 한도에 도달해 조사가 제한되었습니다.",
        "actor": "조사 에이전트",
        "stage": "리서치 실행"
      }
    ],
    "skipped_steps": [
      {
        "plan_step_id": "plan-step-3",
        "plan_step": "가치 평가",
        "detail": "가치 평가",
        "reason": "계획 실행 중 이 단계를 건너뛰었습니다.",
        "actor": "조사 에이전트",
        "stage": "리서치 실행"
      }
    ]
  },
  "format": "A",
  "sections": {
    "key_metrics": [
      {
        "label": "초기 검증 지표",
        "value": "100달러 [1]",
        "original_text": "초기 검증 지표: 100달러 [e1]",
        "original_label": "초기 검증 지표",
        "original_value": "100달러 [e1]",
        "disposition": "accepted",
        "reason": "근거와 인용 형식을 확인했습니다.",
        "actor": "계약 검증기",
        "stage": "근거 및 인용 평가",
        "source_ids": [
          "e1"
        ],
        "plan_step": "시장 자료 수집",
        "plan_step_id": "plan-step-1",
        "unavailable": false
      }
    ],
    "investment_thesis": [
      {
        "text": "초기 검증용 투자 의견입니다. [1, 2]",
        "original_text": "초기 검증용 투자 의견입니다. [e1, e2]",
        "disposition": "accepted",
        "reason": "근거와 인용 형식을 확인했습니다.",
        "actor": "계약 검증기",
        "stage": "근거 및 인용 평가",
        "source_ids": [
          "e1",
          "e2"
        ],
        "plan_step": "보고서 구성",
        "plan_step_id": "plan-step-4",
        "unavailable": false
      }
    ],
    "upside_factors": [
      {
        "text": "매출은 900% 증가했습니다.",
        "original_text": "매출은 900% 증가했습니다.",
        "disposition": "rejected",
        "reason": "수치 주장을 뒷받침하는 출처를 확인할 수 없어 평가에서 제외했습니다.",
        "actor": "계약 검증기",
        "stage": "근거 및 인용 평가",
        "source_ids": [],
        "plan_step": "공시와 재무 검토",
        "plan_step_id": "plan-step-2",
        "unavailable": false
      }
    ],
    "key_risks": [
      {
        "text": "공식 전망 자료를 확보하지 못했습니다.",
        "original_text": "공식 전망 자료를 확보하지 못했습니다.",
        "disposition": "unverified",
        "reason": "주장을 확인할 근거가 제공되지 않았습니다.",
        "actor": "계약 검증기",
        "stage": "근거 및 인용 평가",
        "source_ids": [],
        "plan_step": "가치 평가",
        "plan_step_id": "plan-step-3",
        "unavailable": true
      }
    ]
  }
}
```

`metadata.report_date`와 `metadata.verified_model`은 모델 출력이 아니라 실행 기준일과 사용자가 연결 확인을 마친 모델에서 넣습니다. 모델 출력에는 판정 필드가 없으며, 모델이 자신의 주장을 `accepted`로 선언할 수 없습니다.

### finding 공통 필드

일반 finding은 `text`와 `original_text`를 가집니다. 형식 A의 `key_metrics` 항목은 `label`, `value`, `original_label`, `original_value`, `original_text`를 사용합니다. 두 모양 모두 아래 필드를 포함합니다.

| 필드 | 규칙 |
| --- | --- |
| `disposition` | `accepted`, `rejected`, `unverified` 중 하나 |
| `reason` | 비어 있지 않은 자연스러운 한국어 사유 |
| `actor` | 현재 버전에서는 `계약 검증기` |
| `stage` | 현재 버전에서는 `근거 및 인용 평가` |
| `source_ids` | 원래 근거 ID 목록. accepted는 모두 최상위 `sources`에 존재해야 함 |
| `plan_step` | 결과가 나온 승인 계획 단계의 원문 |
| `plan_step_id` | 승인 계획 ID. accepted/rejected에는 필수 |
| `unavailable` | disposition이 `unverified`일 때만 `true` |

### 평가 판정

- `accepted`: 구조화 주장이 출처 존재 여부, 인용 형식, 수치 근거, 계획 단계 연결 검사를 모두 통과했습니다. 화면용 `[n]`은 같은 `sources` 매핑에서 만듭니다.
- `rejected`: 조사는 되었지만 잘못되었거나 해결되지 않은 인용, 충돌하는 근거 또는 평가 규칙 때문에 보고서의 채택 주장에서는 제외했습니다. 원문과 한국어 거부 사유를 보존합니다.
- `unverified`: 데이터나 근거가 없거나 실행 결과로 확인할 수 없습니다. 일반 섹션에서 제외하고 `확인되지 않은 항목`에 한 번만 모읍니다.

빈 내용은 추측해서 채우지 않습니다. 근거가 없는 내용, 승인 계획과 연결되지 않은 내용, 비어 있는 내용은 `unverified`입니다. 인용 형식이 잘못되었거나 수치 주장의 근거가 확인되지 않은 내용은 원문을 보존한 `rejected`입니다.

### 한 줄 요약 판정

`one_line_summary`는 고정 보고서 구조의 필수 필드이며 브라우저와 PDF의 첫 번째 요약 위치를 유지합니다. 구조 파싱 단계에서는 요약의 문자열 존재 여부를 확인하고, 한 줄인지, 240자 이하인지, 한국어 산문인지, 문장 종결 부호가 1개 이하인지는 finding과 같은 판정 단계에서 검사합니다. 이 문법 규칙을 벗어나도 구조가 완전한 형식 A/C 보고서는 정상화하며, 정확한 원문을 `text`와 `original_text`에 보존하고 해당 요약만 `rejected` 또는 `unverified`로 분류해 명시적인 한국어 사유를 기록합니다. 요약을 자르거나 고쳐 쓰거나 여러 문장을 합치거나 대체 요약을 만들지 않습니다.

거부되거나 확인되지 않은 요약도 첫 번째 요약 위치에서 안전한 일반 텍스트로 렌더링하며 accepted 주장처럼 표시하지 않습니다. 나머지 섹션과 citation/evidence 판정은 독립적으로 유지합니다. JSON이 잘못되었거나 필수 최상위 구조, 형식별 필수 섹션 또는 필수 필드가 없거나 잘못된 경우에만 fallback을 사용합니다.

## 계획 실행 상태

`plan_execution`은 모델 문구가 아니라 실제 `plan.updated`, `tool.failed`, `agent.capped` 등 실행 이벤트에서 파생합니다. 승인 순간의 각 단계는 안정된 `plan-step-N` ID로 잠기며, 실행 중에는 도구·에이전트가 시작될 때 활성화된 모든 ID를 순서대로 보존해 끝까지 유지합니다. 여러 단계가 동시에 활성 상태여도 실패·제한 결과는 원래 단계마다 하나씩 기록합니다. 같은 단계에 후보가 여러 개면 종료 이벤트 도착 순서와 무관하게 도구·에이전트의 안정된 단조 증가 시작 순서로 먼저 정렬한 뒤 `plan_step_id`로 중복 제거하고, 결과 목록은 승인 계획 순서를 따릅니다. 지연된 완료·실패·제한 이벤트를 그때 활성화된 다른 단계에 다시 붙이지 않습니다. 시작 ID가 없는 종료 이벤트는 현재 활성 단계라고 추측하지 않습니다. 엔진이 성공적으로 종료된 시점에도 마지막 이벤트 상태가 `pending` 또는 `active`인 단계는 `skipped`로 정규화하고, 이유를 `완료 여부를 확인할 수 없어 건너뛰었습니다.`로 기록합니다. 실행 중 실제 범위가 달라지면 문구나 순서로 자동 치환하지 않고 수정된 계획을 다시 제시해 사용자 승인을 받습니다.

화면의 전문 역할명은 `Equity Research`를 `기업 분석`, `Quant Research`를 `가격·정량 분석`, `Macro Strategy`를 `거시환경 분석`, `Risk Analysis`를 `위험 분석`, Bull/Bear 검토를 `시나리오·논지 검증`, `Report Synthesis`를 `보고서 구성`으로 표시합니다.

- `approved_plan`: 승인 시점의 계획과 안정된 `plan-step-N` ID
- `completed_steps`: 최종 이벤트에서 완료된 계획 단계
- `failed_steps`: 실행 중 도구나 에이전트 실패가 연결된 단계
- `capped_steps`: 실행 한도에 도달한 기록이 연결된 단계
- `skipped_steps`: 최종 상태가 건너뜀인 단계

실패 또는 제한 기록이 있어도 해당 계획 단계가 나중에 완료될 수 있으므로 목록은 서로 다른 사실을 보존합니다. 대시보드의 `조사 실패/제한/건너뜀` 카드는 세 목록을 합쳐 보여 주되 각 항목의 실제 상태와 사유는 유지합니다.

## 형식 A와 C의 고정 순서

형식 A의 렌더링 순서입니다.

1. 메타데이터
2. `one_line_summary`: 핵심 요약
3. `key_metrics`: 핵심 지표
4. `investment_thesis`: 투자 논지
5. `upside_factors`: 상승 요인
6. `key_risks`: 핵심 위험
7. `확인되지 않은 항목`(항목이 있을 때)
8. `sources`

형식 C의 렌더링 순서입니다.

1. `one_line_summary`와 `executive_summary`: 핵심 요약
2. `company_business_model`: 기업과 사업 모델
3. `industry_competition`: 산업 및 경쟁 구도
4. `results_financial_condition`: 실적 및 재무 상태
5. `valuation`: 밸류에이션
6. `price_technical_analysis`: 가격 및 기술적 분석
7. `catalysts_and_risks`: 촉매와 위험
8. `monitoring_indicators`: 모니터링 지표
9. `확인되지 않은 항목`(항목이 있을 때)
10. `sources`

accepted 항목은 원래 섹션에 정상 표시합니다. rejected 항목은 원래 섹션에 남기고 화면과 PDF 모두 취소선을 표시합니다. 화면은 hover, 키보드 focus, touch click으로 전체 원문, 거부 사유, 평가 주체·단계, 출처를 여는 별도 tooltip/popover를 제공합니다. `title` 속성만 사용하지 않습니다. PDF는 취소선 바로 아래에 거부 사유와 평가 주체·단계를 읽을 수 있는 텍스트로 표시합니다.

unverified 항목은 원래 섹션에서 제거하고 마지막 `확인되지 않은 항목`에 원문, 사유, 계획 단계, 평가 주체·단계, 출처와 함께 한 번만 표시합니다. 항목이 없으면 대시보드는 `0`과 `해당 항목 없음`을 표시하고 보고서의 빈 섹션은 생략합니다.

## 대시보드와 보고서 생성 gate

승인 실행이 성공하고 모든 실행 상태가 종결되면 SSE `web.state`는 먼저 다음 상태를 보냅니다.

```json
{
  "type": "web.state",
  "state": "adjudication_ready",
  "adjudication_ready": true,
  "report_ready": false,
  "adjudication": {
    "schema_version": 1,
    "plan_execution": {},
    "findings": [],
    "sources": []
  }
}
```

이 상태에서는 보고서 본문과 PDF를 표시하지 않습니다. 대시보드는 승인된 계획, 조사 완료, 조사 실패/제한/건너뜀, 평가 채택, 평가 거부, 확인되지 않음의 개수를 보여 줍니다. 각 카드의 버튼은 키보드로 작동하며 항목 원문, 상태·사유, 계획 단계, 평가 주체·단계, 출처를 dialog에 표시합니다.

사용자가 `POST /api/research/{research_id}/generate-report`를 호출하는 생성 버튼을 눌러야 `state: ready_for_followup`, `report_ready: true`가 됩니다. 그때만 동일한 최종 report와 sources payload로 브라우저 본문과 PDF를 만듭니다. PDF endpoint는 gate 전 요청에 `409`를 반환합니다.

취소되거나 실패한 실행은 `adjudication_ready`나 `report_ready`가 되지 않으며 대시보드, 보고서, PDF를 만들지 않습니다. 후속 질문을 시작하면 이전 report, sources, adjudication, 진행 상태와 PDF 가능 상태를 지우고 새 계획부터 반복합니다.

## 인용, 출처와 안전한 출력

원시 근거 ID `[e1]`은 검증된 `sources[].id`와 대조한 뒤 `[1]`로 바뀝니다. 존재하지 않는 ID, 끝나지 않은 인용, 모델이 직접 쓴 `[n]`, 근거 없는 수치 주장은 accepted가 될 수 없습니다. 브라우저와 PDF는 같은 판정 완료 report, 같은 sources 순서, 같은 citation mapping을 사용합니다.

회사명, 모델 응답, finding 원문·사유, 계획 단계와 모든 출처 값은 신뢰하지 않는 일반 텍스트입니다. 브라우저는 DOM 요소를 만들고 `textContent`를 사용합니다. source 값을 링크나 이동 대상으로 사용하지 않습니다. PDF는 ReportLab에 전달하기 전에 텍스트를 이스케이프합니다. API 키는 report, adjudication, SSE, 브라우저 저장소, 로그 또는 PDF에 포함하지 않습니다.
