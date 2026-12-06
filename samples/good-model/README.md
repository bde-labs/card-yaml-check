---
license: apache-2.0
language: [en]
datasets: [org/name]
base_model: org/base
model-index:
  - name: Synthetic model
    results:
      - task:
          type: text-generation
        dataset:
          type: ai2_arc
          name: Synthetic dataset
        metrics:
          - type: accuracy
            value: 0.5
---
