---
license: other
language: en
datasets: [Org Name]
base_model: org/base
base_model_relation: distil
model-index:
  - name: Synthetic model
    results:
      - task:
          type: text-generation
        dataset:
          type: synthetic
        metrics:
          - type: accuracy
            value: 0.5
        source:
          name: x
---
