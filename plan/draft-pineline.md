write random.md to plan to upgrade @generate_passage.py follow:

Create a random part select words and grammars from two database @grammar.db @words.db, every random function depend on weight column. The higher the weight, the greater the probability of occurrence. And create "create_topic" part.
1. At words.db, randomly take 10 words depend on level word distribution variable, these words have to be chosen from the selected domain. And take 10 words from general_vocab depend on level word distribution variable.
    - Put these words into create_topic prompt
    - Tell the api to select at least 10 words which suitable
    - Api return topic and these selected words ID (check if words.db have a ID columns)
2. At grammar.db, take five grammars depend on level of gramma variable randomly.
    - Put these grammars, selected words, topic into generate prompt
    - Tell the API to select one or two grammar which is suitable for the topic
    - Api return passage and ID of selected grammars
3. Create a part what decay weight of every words in the passage in database, and decay weight of selected grammars