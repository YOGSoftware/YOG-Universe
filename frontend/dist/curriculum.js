// A small, deliberately scoped learning library. Grade bands are starting points,
// not diagnoses of ability; learners can explore a different band at any time.
export const GRADE_BANDS = ['K–2', '3–5', '6–8', '9–12'];

export const SUBJECTS = [
  { id: 'math', name: 'Math', description: 'Find patterns. Make sense of numbers.', color: '#7667d5' },
  { id: 'science', name: 'Science', description: 'Ask questions about your world.', color: '#5b967b' },
  { id: 'reading', name: 'Reading & writing', description: 'Discover ideas. Find your voice.', color: '#cd885b' },
  { id: 'creative', name: 'Creative thinking', description: 'Imagine, make, and try a new approach.', color: '#c77698' },
];

export const LESSONS = [
  {
    id: 'pattern-detective', title: 'Be a pattern detective', subject: 'math', gradeBand: 'K–2',
    minutes: 6, description: 'Spot what repeats and predict what comes next.', color: '#7667d5', icon: 'shapes',
    content: [
      { heading: 'Look for the little repeat', text: 'A repeating pattern uses the same small group again and again. In red, blue, red, blue, the little group is red, blue. Say it aloud or tap as you read.' },
      { heading: 'Try a longer group', text: 'A pattern can repeat three things: clap, clap, tap; clap, clap, tap. Find the whole repeating group before you decide what comes next.' },
    ],
    questions: [
      { prompt: 'Red, blue, red, blue, red… What comes next?', options: ['Red', 'Blue', 'Green'], answer: 1, explanation: 'The group red, blue repeats. Blue follows each red.' },
      { prompt: 'Clap, clap, tap; clap, clap… What comes next?', options: ['Clap', 'Tap', 'Jump'], answer: 1, explanation: 'The repeating group is clap, clap, tap. The next action completes that group.' },
    ],
    reflectionPrompt: 'Invent a pattern using words, colors, or movements. What is the little group that repeats?',
  },
  {
    id: 'seed-to-sprout', title: 'A seed’s big adventure', subject: 'science', gradeBand: 'K–2',
    minutes: 7, description: 'Discover what helps a little seed become a plant.', color: '#5b967b', icon: 'leaf',
    content: [
      { heading: 'A tiny beginning', text: 'A seed holds a tiny young plant and stored food. Most seeds need water, air, and a suitable temperature to begin growing. This beginning is called germination.' },
      { heading: 'Roots down, shoots up', text: 'A root usually appears first. Roots take in water and help hold a plant in place. A shoot grows toward the light. As green leaves develop, they use light to help the plant make food.' },
    ],
    questions: [
      { prompt: 'Which helps most seeds start to grow?', options: ['Water, air, and a suitable temperature', 'Paint and glue', 'Only a bright color'], answer: 0, explanation: 'Water, air, and the right temperature help most seeds germinate. Different seeds have different needs.' },
      { prompt: 'Which plant part takes in water from around it?', options: ['A flower petal', 'A root', 'A leaf’s shadow'], answer: 1, explanation: 'Roots take in water. They also help hold the plant in place.' },
    ],
    reflectionPrompt: 'Imagine you are watching a seed grow. What would you look for or draw each day?',
  },
  {
    id: 'story-clues', title: 'Follow the story clues', subject: 'reading', gradeBand: 'K–2',
    minutes: 6, description: 'Use a character’s actions to understand a tiny story.', color: '#cd885b', icon: 'book',
    content: [
      { heading: 'Meet Sam', text: 'Sam carried a little umbrella. Outside, dark clouds filled the sky. Sam heard a rumble and opened the umbrella. Soon, drops tapped on its top.' },
      { heading: 'Words are clues', text: 'A story does not always tell us everything directly. Dark clouds, a rumble, and falling drops are clues that it is raining. We can use the clues to explain why a character acts.' },
    ],
    questions: [
      { prompt: 'Why did Sam open the umbrella?', options: ['To prepare for rain', 'To carry a sandwich', 'To make the sun rise'], answer: 0, explanation: 'The clouds and rumble suggest rain is coming. The falling drops support that idea.' },
      { prompt: 'Which detail is a clue that it began to rain?', options: ['The umbrella was little', 'Sam was outside', 'Drops tapped on the umbrella'], answer: 2, explanation: 'Drops tapping on the umbrella are direct evidence that rain started.' },
    ],
    reflectionPrompt: 'Tell or write one more sentence about Sam. Which clue in the story helped you choose it?',
  },
  {
    id: 'fraction-garden', title: 'Grow a fraction garden', subject: 'math', gradeBand: '3–5',
    minutes: 8, description: 'Explore equal parts and discover equivalent fractions.', color: '#7667d5', icon: 'leaf',
    content: [
      { heading: 'Share the space equally', text: 'Imagine a garden divided into 4 equal beds. If 1 bed grows carrots, carrots take up 1/4 of the garden. The bottom number counts all the equal parts. The top number counts the parts we are describing.' },
      { heading: 'Different names, same amount', text: 'If each of the 4 beds is split in half, the garden has 8 equal beds. The carrot space now covers 2 of them. Its size did not change: 1/4 equals 2/8. Equal fractions can look different and still describe the same amount.' },
    ],
    questions: [
      { prompt: 'A garden has 4 equal beds. Flowers fill 3 beds. What fraction grows flowers?', options: ['1/3', '3/4', '4/3', '1/4'], answer: 1, explanation: 'Three of the four equal beds grow flowers, so the fraction is 3/4.' },
      { prompt: 'Which fraction describes the same amount as 1/2?', options: ['1/4', '2/3', '2/4', '3/4'], answer: 2, explanation: 'Split each half into two equal parts. One half then contains 2 of the 4 equal parts, so 1/2 = 2/4.' },
      { prompt: 'Why do the garden beds need to be equal in size?', options: ['So each counted part represents the same amount', 'So every plant is the same color', 'They do not need to be equal'], answer: 0, explanation: 'When we use a fraction to describe parts of one whole this way, each counted part must represent an equal share.' },
    ],
    reflectionPrompt: 'Describe or sketch another way to show that 1/2 and 2/4 are equal. What stays the same?',
  },
  {
    id: 'earth-in-motion', title: 'Why does day turn to night?', subject: 'science', gradeBand: '3–5',
    minutes: 8, description: 'Picture Earth turning and uncover the day-and-night cycle.', color: '#5b967b', icon: 'planet',
    content: [
      { heading: 'One planet, two sides', text: 'The Sun lights the side of Earth that faces it. That side has daytime. The side facing away has nighttime. Earth is shaped roughly like a ball, so sunlight cannot reach every part of its surface at once.' },
      { heading: 'A daily turn', text: 'Earth spins on an imaginary line called its axis. One turn takes about 24 hours. As your part of Earth turns toward the Sun, you experience sunrise. As it turns away, you experience sunset. Earth also travels around the Sun, but that journey takes about a year.' },
    ],
    questions: [
      { prompt: 'What is the main cause of day and night?', options: ['Earth spinning on its axis', 'The Moon turning off the Sun', 'Clouds covering the whole planet'], answer: 0, explanation: 'Earth’s rotation carries places into and out of the sunlit side of the planet.' },
      { prompt: 'About how long does one full turn of Earth take?', options: ['One hour', '24 hours', 'One year'], answer: 1, explanation: 'Earth completes roughly one rotation in 24 hours. Its orbit around the Sun takes about a year.' },
    ],
    reflectionPrompt: 'How could a ball and a flashlight help someone understand day and night? Describe what you would move.',
  },
  {
    id: 'design-for-everyone', title: 'Design a better playground', subject: 'creative', gradeBand: '3–5',
    minutes: 9, description: 'Practice listening, imagining, and improving an idea.', color: '#c77698', icon: 'spark',
    content: [
      { heading: 'Start with people', text: 'A useful design starts with the people who will use it. Before changing a playground, ask children what they enjoy and what makes playing difficult. People may need different kinds of movement, quiet, shade, or access.' },
      { heading: 'Make a small first version', text: 'A prototype is an early version of an idea. You might draw a playground map or make a paper model. Share it, listen to feedback, and improve one part. A first idea does not need to be perfect to teach you something.' },
    ],
    questions: [
      { prompt: 'What is a useful first step when designing a playground?', options: ['Choose your favorite color and stop', 'Ask the children who will use it about their needs', 'Make every activity exactly the same'], answer: 1, explanation: 'Listening to the people who will use a design helps you understand different needs before you choose a solution.' },
      { prompt: 'Someone says your model needs a quieter space. What could you do next?', options: ['Ignore them because the model is finished', 'Ask what would help and try a revised model', 'Decide the whole project failed'], answer: 1, explanation: 'Feedback can guide a useful revision. Ask questions, try a change, and see whether it helps.' },
    ],
    reflectionPrompt: 'Choose one playground improvement. Who might it help, and how could you test your idea with them?',
  },
  {
    id: 'recipe-ratios', title: 'The secret of a great mix', subject: 'math', gradeBand: '6–8',
    minutes: 9, description: 'Use ratios and scale factors to keep a recipe in balance.', color: '#7667d5', icon: 'flask',
    content: [
      { heading: 'Compare two quantities', text: 'A fruit drink uses 2 cups of juice for every 3 cups of water. Its juice-to-water ratio is 2:3. One batch has 5 cups altogether, so juice is 2/5 of the total drink. A part-to-part ratio and a part-to-whole fraction describe different comparisons.' },
      { heading: 'Scale both sides', text: 'To keep the same mix, multiply both quantities by the same factor. Doubling the batch gives 4 cups of juice and 6 cups of water. Adding the same number to both quantities does not generally preserve the ratio.' },
    ],
    questions: [
      { prompt: 'A mix uses juice and water in a 2:3 ratio. How much water goes with 6 cups of juice?', options: ['7 cups', '8 cups', '9 cups', '12 cups'], answer: 2, explanation: 'Six cups is 3 times 2 cups. Multiply the water by 3 too: 3 × 3 = 9 cups.' },
      { prompt: 'In the original 2-cup juice and 3-cup water mix, what fraction of the total is juice?', options: ['2/3', '2/5', '3/5', '3/2'], answer: 1, explanation: 'The whole mix is 2 + 3 = 5 cups. Juice accounts for 2 of those 5 cups.' },
      { prompt: 'Which mix has the same juice-to-water ratio as 2:3?', options: ['4:5', '3:4', '8:12', '6:6'], answer: 2, explanation: 'Multiplying both 2 and 3 by 4 gives 8:12. Both quantities must scale by the same factor.' },
    ],
    reflectionPrompt: 'Describe a real situation where keeping a ratio constant matters. How would you scale it up?',
  },
  {
    id: 'ecosystem-connections', title: 'Everything is connected', subject: 'science', gradeBand: '6–8',
    minutes: 10, description: 'Trace energy through a food web and reason about change.', color: '#5b967b', icon: 'leaf',
    content: [
      { heading: 'Follow the energy', text: 'In a simple food chain, grass is eaten by a grasshopper, which is eaten by a frog. Arrows point from food to the organism that eats it: grass → grasshopper → frog. They show a direction of energy transfer. Most food webs begin with producers that capture energy from sunlight.' },
      { heading: 'A web, not just a line', text: 'Real ecosystems contain many connected food chains. If grasshoppers become less common, frogs may have less food, but some frogs can eat other prey. Predicting the full effect requires evidence about the whole web, including alternative foods and environmental conditions.' },
    ],
    questions: [
      { prompt: 'What does the arrow in grass → grasshopper represent?', options: ['Grass chasing grasshoppers', 'Energy moving from the food to its eater', 'Grasshoppers creating sunlight'], answer: 1, explanation: 'Food-chain arrows show the direction energy is transferred when one organism consumes another.' },
      { prompt: 'Grasshoppers decline. What is the most careful prediction about frogs?', options: ['Every frog will certainly disappear', 'Nothing could change', 'Frogs may have less food; other prey and conditions also matter'], answer: 2, explanation: 'A food web has multiple connections. A prediction should consider other food sources and avoid claiming certainty without evidence.' },
    ],
    reflectionPrompt: 'Choose one connection in a local ecosystem. What evidence would help you predict the effect of changing it?',
  },
  {
    id: 'claim-evidence-reasoning', title: 'Make a case that holds up', subject: 'reading', gradeBand: '6–8',
    minutes: 9, description: 'Connect a claim to evidence with clear reasoning.', color: '#cd885b', icon: 'book',
    content: [
      { heading: 'Three pieces of an argument', text: 'A claim states what you think. Evidence gives relevant observations, data, or reliable information. Reasoning explains why the evidence supports the claim. An opinion becomes more convincing when readers can follow that connection.' },
      { heading: 'Match your claim to your evidence', text: 'Suppose a class records less litter near a new recycling station during one week. That observation supports investigating whether the station helped. It does not prove that recycling stations always reduce litter everywhere: weather, attendance, and other changes may also matter.' },
    ],
    questions: [
      { prompt: 'Which sentence provides evidence about litter?', options: ['Our school should be cleaner', 'Students counted 12 pieces on Monday and 5 on Friday', 'Recycling is obviously the best'], answer: 1, explanation: 'The count is a specific observation. The other choices express a preference or an unsupported judgment.' },
      { prompt: 'What is the job of reasoning in an argument?', options: ['To repeat the claim with more confidence', 'To explain how the evidence supports the claim', 'To hide evidence that disagrees'], answer: 1, explanation: 'Reasoning makes the link between the evidence and the claim visible so readers can evaluate it.' },
    ],
    reflectionPrompt: 'Write a claim about your learning today. Add one piece of evidence and explain how it supports your claim.',
  },
  {
    id: 'chance-and-small-samples', title: 'Can you trust a lucky streak?', subject: 'math', gradeBand: '9–12',
    minutes: 11, description: 'Separate probability, independence, and small-sample results.', color: '#7667d5', icon: 'compass',
    content: [
      { heading: 'A probability is not a promise', text: 'For an ideal fair coin, the probability of heads is 1/2 on every toss. In 10 independent tosses, the expected number of heads is 5, but any count from 0 to 10 is possible. An expected value describes a long-run average, not a guaranteed result for one trial set.' },
      { heading: 'The coin has no memory', text: 'Independent tosses do not affect one another. After four heads in a row, the next fair toss still has a 1/2 chance of heads. A larger sample often gives a more stable estimate of a probability, but a sample must also be collected in a way that fits the question.' },
    ],
    questions: [
      { prompt: 'An ideal fair coin lands heads four times. What is the chance of heads on the next independent toss?', options: ['1/5', '1/2', '4/5', '0'], answer: 1, explanation: 'Independence means the earlier outcomes do not change the next toss. The probability remains 1/2.' },
      { prompt: 'What does “5 expected heads in 10 fair tosses” mean?', options: ['Every set of 10 must contain exactly 5 heads', 'The average across many sets tends toward 5 heads', 'The first 5 tosses must be heads'], answer: 1, explanation: 'Expected value is a theoretical average across repeated trials. Individual sets can differ from that average.' },
    ],
    reflectionPrompt: 'Where have you seen someone mistake a short streak for a rule? What additional evidence would improve the conclusion?',
  },
  {
    id: 'energy-that-changes-form', title: 'Where does the energy go?', subject: 'science', gradeBand: '9–12',
    minutes: 11, description: 'Account for energy transfers and calculate efficiency.', color: '#5b967b', icon: 'flask',
    content: [
      { heading: 'Track the whole system', text: 'Energy is conserved: it can transfer between objects or change form, but it is not created or destroyed. A lamp converts electrical energy into light and thermal energy. Calling some energy “wasted” means it did not serve our intended purpose, not that it vanished.' },
      { heading: 'Useful output divided by input', text: 'Efficiency compares a chosen useful energy output with the energy input: efficiency = useful output ÷ total input × 100%. If a device receives 100 joules and produces 25 joules of useful light, its efficiency for that purpose is 25%. The remaining energy is transferred in other forms, often heating the surroundings.' },
    ],
    questions: [
      { prompt: 'A device receives 200 J and produces 60 J of useful output. What is its efficiency?', options: ['30%', '60%', '140%', '3.3%'], answer: 0, explanation: 'Divide useful output by total input: 60 ÷ 200 × 100% = 30%. Thirty percent of the input served the chosen purpose.' },
      { prompt: 'What happens to energy that is not counted as useful output?', options: ['It is destroyed', 'It is transferred or transformed in other ways', 'It becomes negative energy'], answer: 1, explanation: 'Energy is conserved. It may heat the device or surroundings, produce sound, or leave the chosen system in another form.' },
    ],
    reflectionPrompt: 'Choose an everyday device. Define its useful output and describe two ways energy could leave the device.',
  },
  {
    id: 'read-beyond-the-headline', title: 'Read beyond the headline', subject: 'reading', gradeBand: '9–12',
    minutes: 12, description: 'Evaluate a source and distinguish association from causation.', color: '#cd885b', icon: 'book',
    content: [
      { heading: 'Inspect the evidence trail', text: 'A confident headline is not enough to establish a claim. Look for the original source, the author’s relevant expertise, the method, the date, and what was actually measured. Check whether independent, relevant sources support the claim. A source’s reputation helps guide evaluation, but it does not replace examining its evidence.' },
      { heading: 'Together does not always mean because', text: 'Imagine a survey finds that students who join a study club have higher test scores. The survey shows an association. It does not, by itself, establish that the club caused the difference. Prior achievement, available study time, or self-selection could also help explain the result.' },
    ],
    questions: [
      { prompt: 'A headline claims a new study method doubles learning. What is the strongest next step?', options: ['Share it because the claim is exciting', 'Find the original study and examine its methods and measurements', 'Accept it if the page looks professional'], answer: 1, explanation: 'The original evidence helps you check what was measured, how the comparison was made, and whether the headline overstates the findings.' },
      { prompt: 'A survey finds study-club members score higher. Which conclusion is justified by that result alone?', options: ['The club definitely caused higher scores', 'Club membership and scores are associated in the sample', 'Every student will improve by joining'], answer: 1, explanation: 'The survey supports an association in the observed sample. Establishing causation requires addressing other explanations and studying the design.' },
      { prompt: 'Which could be an alternative explanation for the study-club result?', options: ['Students with more available study time may be more likely to join', 'An association always proves causation', 'Numbers cannot have uncertainty'], answer: 0, explanation: 'Available study time could influence both joining a club and test performance. It is a possible confounding factor to investigate.' },
    ],
    reflectionPrompt: 'Write one question you would ask before trusting a dramatic education headline. Explain how the answer would affect your judgment.',
  },
];
