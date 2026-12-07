# Pilot Benchmark 3 Models — Digital Scholar V7.0-RC (30 tác vụ × 3 model)

> **Lưu ý phạm vi:** Đây là **pilot benchmark** (30 tác vụ công khai trong `eval/`, không dùng `User_Profile.md` hay dữ liệu riêng tư), dùng kiểm định tất định + đối chiếu gold data (không dùng 1 LLM judge duy nhất).

## 1. Cấu hình Endpoint, Provider & Pricing Tier

| Model ID | Channel / Pricing Tier | Endpoint | Giá áp dụng (per 1M tok) |
| :--- | :--- | :--- | :--- |
| `openai/gpt-5.6-luna` | `openrouter_paid` | `https://openrouter.ai/api/v1` | `$0.200 in / $1.200 out` |
| `deepseek/deepseek-v4-pro` | `openrouter_paid` | `https://openrouter.ai/api/v1` | `$0.737 in / $1.515 out` |
| `gemini-2.5-flash` | `google_ai_studio_free` | `https://generativelanguage.googleapis.com` | `$0` billed (Free Tier) — ref Paid: `$0.30/$2.50` |

## 2. Kết quả tách theo từng nhóm tác vụ

### Nhóm `deep_track`
| Model | Pass | Errors | Schema Valid | Grounding | Cost USD (Billed / Ref) | Mean TTFT | Mean Total | Mean tok/s | Usage Missing |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `openai/gpt-5.6-luna` | 8/12 (67%) | 0 | n/a | n/a | `$0.00588` | 2374.7ms | 3796.4ms | 70.3 | 0 |
| `deepseek/deepseek-v4-pro` | 12/12 (100%) | 0 | n/a | n/a | `$0.02766` | 4750.6ms | 8630.1ms | 127.4 | 0 |
| `gemini-2.5-flash` | 12/12 (100%) | 0 | n/a | n/a | `$0.00000` (ref `$0.01367`) | 2547.2ms | 5153.4ms | 104.9 | 0 |

### Nhóm `co_analyst`
| Model | Pass | Errors | Schema Valid | Grounding | Cost USD (Billed / Ref) | Mean TTFT | Mean Total | Mean tok/s | Usage Missing |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `openai/gpt-5.6-luna` | 4/5 (80%) | 0 | 5/5 | 0.975 | `$0.00468` | 3497.8ms | 6726.1ms | 103.5 | 0 |
| `deepseek/deepseek-v4-pro` | 3/5 (60%) | 0 | 3/5 | 1.000 | `$0.01565` | 12623.1ms | 16861.7ms | 113.4 | 0 |
| `gemini-2.5-flash` | 5/5 (100%) | 0 | 5/5 | 1.000 | `$0.00000` (ref `$0.00543`) | 4885.0ms | 5757.7ms | 105.6 | 0 |

### Nhóm `claim_extraction`
| Model | Pass | Errors | Schema Valid | Grounding | Cost USD (Billed / Ref) | Mean TTFT | Mean Total | Mean tok/s | Usage Missing |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `openai/gpt-5.6-luna` | 1/5 (20%) | 0 | 1/5 | 1.000 | `$0.00502` | 2712.9ms | 6152.3ms | 126.2 | 0 |
| `deepseek/deepseek-v4-pro` | 0/5 (0%) | 0 | 0/5 | n/a | `$0.01731` | n/a | 16738.9ms | 140.2 | 0 |
| `gemini-2.5-flash` | 1/5 (20%) | 0 | 1/5 | 1.000 | `$0.00000` (ref `$0.00961`) | 5154.6ms | 8076.1ms | 152.0 | 0 |

### Nhóm `conflict_classification`
| Model | Pass | Errors | Schema Valid | Grounding | Cost USD (Billed / Ref) | Mean TTFT | Mean Total | Mean tok/s | Usage Missing |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `openai/gpt-5.6-luna` | 5/8 (62%) | 0 | 8/8 | n/a | `$0.00141` | 1830.6ms | 2257.7ms | 44.4 | 0 |
| `deepseek/deepseek-v4-pro` | 6/8 (75%) | 0 | 8/8 | n/a | `$0.01556` | 9124.2ms | 9397.5ms | 130.1 | 0 |
| `gemini-2.5-flash` | 4/8 (50%) | 0 | 8/8 | n/a | `$0.00000` (ref `$0.00224`) | 4036.9ms | 4347.7ms | 32.7 | 0 |

## 3. Tổng hợp chi phí & token toàn phiên (30 tác vụ / model)
| Model | Prompt Tokens | Completion Tokens | Billed Cost USD | Paid Ref USD | Missing Usage |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `openai/gpt-5.6-luna` | 14294 | 11774 | `$0.01699` | - | 0 |
| `deepseek/deepseek-v4-pro` | 19556 | 40783 | `$0.07618` | - | 0 |
| `gemini-2.5-flash` | 14440 | 10651 | `$0.00000` | `$0.03096` | 0 |
