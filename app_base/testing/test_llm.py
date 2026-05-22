from pipeline.llm import LLM

llm = LLM(model="mistral")
response = llm.generate("What is anatomy?")
print(response)
