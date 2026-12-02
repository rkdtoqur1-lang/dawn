# 01. SiC MOSFET 구조 · 공정 ↔ Wafer DC 파라미터 매핑

> **학습 목표:** Wafer Probe(CP/EDS)에서 측정하는 핵심 DC 파라미터(`V_th`, `R_ds(on)`, `BV_dss`, `I_dss`, `I_gss`, `V_sd`)가 SiC MOSFET의 어떤 구조·팹 공정 변수에서 비롯되는지 인과관계로 연결한다.

---

## 1. 왜 SiC는 Si와 테스트 감각이 다를까?

4H-SiC는 Si 대비 **밴드갭이 약 3배(3.26 eV vs 1.12 eV)**, **임계 전계(`E_c`)가 약 10배**, **열전도도가 약 3배** 높습니다. 이 물성이 Wafer DC 테스트에서 두 가지 중요한 특징을 만듭니다.

1. **이상적 누설전류(`I_dss`)가 극도로 작다**
   - 밴드갭이 커서 고유 캐리어 농도(`n_i`)가 Si보다 수십 자릿수 낮습니다.
   - 따라서 상온 Wafer DC에서 `I_dss`가 튄다면 단순 열적 누설이 아니라 **거의 대부분 결정 결함(Epi defect), 에지 터미네이션 이상, 표면/산화막 결함** 신호입니다.
2. **채널 저항(`R_ch`)과 게이트 산화막(`SiC/SiO₂`)의 비중이 크다**
   - 임계 전계가 높아 같은 내압(`BV_dss`)을 훨씬 얇고 도핑이 높은 드리프트층(`N- Epi`)으로 구현할 수 있습니다.
   - 드리프트 저항(`R_drift`)이 크게 줄어든 대신, 650V~1200V급에서는 **SiC/SiO₂ 계면 트랩(`D_it`)에 따른 채널 저항(`R_ch`)과 `V_th` 산포**가 소자 성능과 수율을 강하게 좌우합니다.

---

## 2. SiC MOSFET 단면 구조: Planar vs Trench

```mermaid
flowchart TD
    S["Source Metal + N+ Source / P+ Body Contact"] --> P["P-well (Channel 형성, V_th 결정)"]
    P --> G["Gate Oxide + Poly-Si Gate (D_it, t_ox, I_gss)"]
    P --> J["JFET 영역 (Planar) 또는 Trench 측벽 + P-shield (Trench)"]
    J --> D["N- Drift Epi (BV_dss, R_drift, 결정결함)"]
    D --> SUB["N+ SiC Substrate + Backside Metal (R_sub, R_back)"]
```

| 구분 | Planar MOSFET (DMOSFET) | Trench MOSFET (UMOSFET) |
| --- | --- | --- |
| **전류 경로** | 수평 채널 → JFET 영역 → 수직 드리프트 | 수직 채널(트렌치 측벽) → 수직 드리프트 |
| **장점** | 공정이 상대적으로 성숙하고 안정적, 게이트 산화막 전계 집중 관리가 용이 | JFET 저항 제거 + 셀 집적도 향상 → **낮은 `R_ds(on)`**, 측벽 결정면 특성으로 높은 채널 이동도 |
| **핵심 취약점** | **JFET 영역 트레이드오프** (좁히면 게이트 보호 유리하지만 `R_jfet` 증가, 넓히면 `R_jfet` 감소하지만 차단 시 산화막 전계 증가) | **트렌치 바닥 모서리 전계 집중** → 산화막 파괴·`I_gss` 위험이 커서 깊은 **P-shield** 구조와 정렬 정밀도가 필수 |

---

## 3. `R_ds(on)` 성분 분해 (Wafer DC 관점)

MOSFET이 완전히 켜졌을 때 측정하는 `R_ds(on)`은 단일 저항이 아니라 아래 직렬 성분들의 합입니다.

$$R_{ds(on)} = R_{contact} + R_{ch} + R_{acc} + R_{jfet} + R_{drift} + R_{sub} + R_{back}$$

- **650V ~ 1200V급 SiC MOSFET:** `R_ch`(계면 트랩·채널 이동도), `R_jfet`(Planar), `R_drift`(Epi), `R_sub`(기판 두께)가 고루 영향을 줍니다. 특히 **채널 저항(`R_ch`) 비중이 Si 대비 매우 큽니다.**
- **1700V ~ 3300V+ 고내압급:** 두꺼운 Epi가 필요해지므로 `R_drift` 비중이 지배적으로 커집니다.
- **Wafer Probe 주의점:** 4-wire(Kelvin) 센싱이 완벽하지 않거나 Probe needle 오염·오버드라이브 부족 시, 실제 칩 저항 외에 **`R_probe_contact`가 `R_ds(on)`과 `V_sd`에 그대로 얹혀** 거짓 불량(Overkill)을 유발합니다.

---

## 4. 핵심 팹 공정 ↔ Wafer DC 파라미터 매핑표

| 팹 공정 단계 | 주요 변동 변수 / 결함 | Wafer DC 파라미터 변화 | 물리적 메커니즘 요약 |
| --- | --- | --- | --- |
| **N- Epi 성장** | Epi 두께(`t_epi`) 증가 또는 도핑(`N_d`) 감소 | `BV_dss` ↑, `R_ds(on)` ↑ | 공핍층이 넓게 형성돼 내압은 오르지만 드리프트 저항 증가 |
| **N- Epi 성장** | Epi 두께(`t_epi`) 감소 또는 도핑(`N_d`) 증가 | `BV_dss` ↓, `R_ds(on)` ↓ | 전계가 임계치에 빨리 도달해 내압 하락, 대신 저항 감소 |
| **N- Epi 결함** | Triangle, Carrot, Micropipe, Downfall | `I_dss` 급증, `BV_dss` 조기 항복, `I_gss` 쇼트 | 결정 결함이 누설 경로 또는 국부 전계 집중점(킬러 결함)으로 작용 |
| **이온주입 (P-well)** | P-well 도핑 농도 증가 | `V_th` ↑, `R_ds(on)` ↑ | 채널 반전에 필요한 게이트 전압 증가 및 채널 저항 상승 |
| **이온주입 (P-well)** | P-well 도핑 감소 또는 채널 길이 축소 | `V_th` ↓, `R_ds(on)` ↓, `I_dss` ↑ 위험 | 문턱전압 하락, 심하면 드레인 전계가 소스까지 닿는 Punch-through 발생 |
| **Edge Termination** | JTE / Guard Ring 도핑 불균형 | `BV_dss` ↓ (칩 외곽 항복) | 활성 영역(Active)보다 외곽 전계 완화가 실패해 조기 항복 |
| **고온 활성화 어닐링** | 1600~1800°C 어닐링 시 표면 거칠기(Step bunching) | `R_ds(on)` ↑, 산화막 신뢰성 저하 | 표면 요철이 채널 이동도 저하 및 국부 산화막 박막화 유발 |
| **Gate Oxide & 질화처리(NOA)** | 산화막 두께(`t_ox`) 증가 | `V_th` ↑, `R_ds(on)` ↑ (고정 `V_gs` 기준) | 단위면적당 게이트 정전용량(`C_ox`) 감소 → 같은 `V_gs`에서 채널 전하 감소 |
| **Gate Oxide & 질화처리(NOA)** | `t_ox` 감소 또는 국부 핀홀/박막화 | `V_th` ↓, `I_gss` ↑, 게이트 쇼트 | 산화막 전계 상승 및 터널링/외인성 결함 파괴 |
| **Gate Oxide & 질화처리(NOA)** | NO/N₂O 질화처리 미흡 (`D_it` 증가) | `V_th` 변동/히스테리시스 ↑, `R_ds(on)` ↑ | 계면 트랩이 전자를 포획해 이동도 저하 및 `V_th` 불안정 야기 |
| **전면/후면 메탈 & 오믹 어닐링** | Ni 실리사이드 오믹 접촉 불량, Backgrind 두께 편차 | `R_ds(on)` ↑, `V_sd` ↑ (`V_th`/`BV_dss` 정상) | 채널·내압과 무관하게 직렬 기생 저항(`R_contact`, `R_sub`, `R_back`)만 상승 |
| **Passivation** | 크랙, 보이드, 표면 오염 | 고전압 `BV_dss` 시 Arcing, `I_dss` 불안정 | Wafer Probe 고전압 인가 시 공기/표면 절연 파괴 발생 |

---

## 5. Wafer DC 실무 빠른 원인 추론 치트시트

단일 파라미터 하나만 보지 말고 **상관관계 조합(Correlation Signature)**으로 보면 팹 원인을 훨씬 정확히 좁힐 수 있습니다.

1. **`BV_dss` ↓ + `R_ds(on)` ↓ (동시에 이동, `V_th`는 정상)**
   - 가장 먼저 의심: **N- Epi 도핑 증가 또는 두께 감소**
2. **`V_th` ↓ + `R_ds(on)` ↓ (동시에 이동, `BV_dss`는 정상)**
   - 가장 먼저 의심: **Gate Oxide(`t_ox`) 박막화** 또는 **P-well 도핑 감소**
3. **`V_th` ↑ + `R_ds(on)` ↑ (동시에 이동, `BV_dss`는 정상)**
   - 가장 먼저 의심: **Gate Oxide(`t_ox`) 후막화**, **P-well 도핑 증가**, 또는 **NOA 미흡으로 인한 `D_it` 증가**
4. **`R_ds(on)` ↑ + `V_sd` ↑ (반면 `V_th`, `BV_dss`, `I_dss` 모두 정상)**
   - 가장 먼저 의심: **오믹 접촉 불량(`R_contact`)**, **Backgrind 두께 두꺼움(`R_sub`)**, 또는 **Probe Card 접촉 저항 증가** (장비/프로브 이슈부터 크로스체크!)
5. **`I_dss` 급증 또는 `BV_dss`만 단독 저하 (`R_ds(on)`, `V_th` 정상)**
   - 웨이퍼 내 국부(랜덤/클러스터)라면: **Epi 킬러 결함(Triangle/Carrot/Micropipe)**
   - 웨이퍼 전체·링(Ring) 패턴이라면: **Edge Termination(JTE/FLR) 도핑 편차** 또는 **Passivation/고전압 Arcing**

---

## 6. 실무 시나리오 복습 퀴즈

1. **시나리오 1:** 특정 Lot의 Wafer DC 결과를 보니 `BV_dss`와 `V_th`, `I_dss`, `I_gss`는 모두 타겟 중앙값인데, **`R_ds(on)`과 Body Diode 순방향 전압(`V_sd`)만 전체적으로 높게** 나왔습니다. 팹 공정 원인과 테스트/프로브 원인을 각각 1가지 이상 짚어보세요.
2. **시나리오 2:** 한 웨이퍼에서 **`V_th`가 평소보다 낮아지고 `R_ds(on)`도 같이 낮아졌는데**, 어떤 두 가지 핵심 팹 공정 변수를 의심할 수 있으며, 이 둘을 구분하려면 어떤 추가 DC 지표(또는 신뢰성 징후)를 눈여겨봐야 할까요?
3. **시나리오 3:** Planar SiC MOSFET 대비 Trench SiC MOSFET이 `R_ds(on)` 측면에서 유리한 물리적 이유 2가지와, 그 대가로 생기는 구조적 취약점 1가지를 설명해 보세요.
