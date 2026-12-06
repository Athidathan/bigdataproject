### **Lecture 1: Course Overview & Introduction to Analytics**

- **Course Structure & Delivery**: CS5002 Theory (4 credits), CS5004 Practice/Lab (2 credits, Python-based implementation).
- **Core Components of Data Analytics**: Descriptive Analytics, Predictive Analytics, and Systems/Storage for Efficient Analytics.
- **Four Categorical Views of Analytics**:
    - **Descriptive**: Identifies _what_ happened in the data.
    - **Diagnostic**: Explains _why_ specific patterns occurred.
    - **Predictive**: Determines _what is likely_ to occur in the future.
    - **Prescriptive**: Recommends future actions to avoid risks or reach desired states.

---

### **Lecture 2: Data Science & Processing $DSP$ Overview**

- **Data Ecosystem Roles**:
    - **Data Scientists**: Develop ML models and algorithms to predict outcomes.
    - **Big Data Professionals / Engineers**: Design scalable storage, pipeline architectures, and handle processing system bottlenecks.
    - **Data Analysts**: Clean, summarize, and package data for business insights.
- **Real-World Applications of Data Mining**:
    - **Email Services (Gmail)**: Spam classification, Priority Inbox pattern mining, primary/social/promotions tab categorization, mined subject/body text.
    - **Banking & Finance**: Loan risk classification, customer retention, credit card fraud/outlier analysis.
    - **E-Commerce (Amazon)**: Recommendation engines ("Customers who bought X also bought Y") and Anticipatory Package Shipping (2012 patent).
    - **Streaming Portals (Netflix)**: User interaction mining (pause, rewind, fast-forward, abandoned content) to power recommendation engines.
    - **Social Media & Ride-Hailing**: Facebook "People You May Know", targeted mobile advertising, search relevance, Uber data mining, user profiling ("This Is Your Digital Life").
    - **Healthcare & PharmacoVigilance**: Measuring treatment effectiveness, Adverse Drug Reaction $ADR$ prediction, and drug safety surveillance.
- **Key Researchers & Pioneers**: Dr. Jeffrey D. Ullman, Dr. Rajeev Motwani (Stanford, mentor to Google founders), Dr. Jiawei Han, Dr. Sanguthevar Rajaseakaran.
- **Highlighted Research Initiatives**: Novel text/image compression via FPM, fake news detection, emotion recognition for suicidal tendency detection, unsupervised video summarization, online course moderation.

---

### **Lecture 3: Introduction to Data Analytics**

- **Data vs. Information**: Data as raw input vs. Information as processed output resulting from computational processing.
- **Tool Capabilities Paradigm**:
    - **Excel vs. C**: High-level end-user data processing capabilities without manual low-level coding.
    - **DBMS vs. C File Handling**: Manual file handling lacks integrity guarantees, whereas DBMS automates data management.
    - **DBMS vs. Data Mining**: DBMS handles explicit information retrieval, while Data Mining / KDD extracts implicit, hidden patterns and knowledge.
- **Exploratory Data Analytics $EDA$**: Summarized views of data, generating metadata ("Data about Data").
- **Taxonomy of Data Types**:
    - **Qualitative / Categorical**: **Nominal** (unordered sets, e.g., gender, state names—sorting alphabetically does not make state names ordinal) vs. **Ordinal** (ordered sequences, e.g., pollution color codes, weather ranks).
    - **Quantitative / Numeric**: **Continuous** (real-valued/floats) vs. **Discrete** (countable integers).
- **Data Granularity Operations**:
    - **Roll-Up**: Aggregating data up to higher-level abstraction (root view, e.g., annual sales).
    - **Drill-Down**: Decomposing aggregated data into leaf-level detailed views (e.g., daily sales, ticker data).
- **Core Reference Literature**: Han & Kamber (_Data Mining Concepts & Techniques_), Jeffrey Ullman (_Mining Massive Datasets_), NPTEL Data Analytics, FIMI repository, PySpark/Hadoop.

---

### **Lecture 4: Data Representation Mechanisms**

- **Graphical Selection Guidelines & Representation Rules**:
    - **Pie Charts**: Proportional breakdown measured in degrees (360°) and percentages (100%), including Exploded Pie, Pie of Pie, Bar of Pie, 3D Pie; rule: recommended for $\le 5$ discrete categories.
    - **Bar Graphs & Histograms**: Bar graphs for discrete categories (>5 classes); Histograms for continuous numeric distributions (unimodal, bimodal, normal, Poisson).
    - **Stem-and-Leaf Plots**: Displays shape while preserving exact raw data values; back-to-back plots for section comparisons; key notation $`9 | 2` = 92$; advantages (outlier detection, preserves values) & limitations (impractical for large datasets).
    - **Box Plots**: Data dispersion, five-number summary (Min, Q1, Median/Q2, Q3, Max), Interquartile Range $IQR$, outlier detection (1.5 × IQR fences), quartile percentages (75% data $\ge Q_1$).
    - **Scatter Plots**: Bivariate continuous numerical pairs, evaluating correlation direction and strength (line/curve fit).

---

### **Lecture 5: KDD Phases & Data Preprocessing Techniques**

- **Knowledge Discovery in Databases $KDD$ Pipeline**: Data Cleaning, Data Integration, Data Selection, Data Transformation, Data Mining, Pattern Evaluation, Knowledge Presentation.
- **KDD Terminology Critique**: "Data Mining" as a misnomer (dirt vs. gold extraction analogy; conflating a single phase with the full pipeline).
- **Data Quality Dimensions**: Accuracy, completeness, consistency, timeliness, believability, interpretability.
- **Preprocessing Operations**:
    - **Data Cleaning**: Handling missing values, noisy data smoothing (binning by bin means/medians/boundaries, regression, clustering), outlier removal.
    - **Data Integration**: Schema matching, entity identification, redundancy checks (correlation analysis, covariance).
    - **Data Transformation & Discretization**: Min-Max normalization, Z-Score normalization (standardization: mean=0, std=1), Decimal Scaling normalization, concept hierarchy generation/climbing.
    - **Data Reduction**: Dimensionality reduction (PCA, wavelets, feature selection), Numerosity reduction (parametric models, histograms, clustering, sampling, data cubes), Data compression.

---

### **Lecture 6: Frequent Pattern Mining & Apriori Algorithm**

- **Association Rule Mining $ARM$ Foundations**: Market Basket Analysis $MBA$, Transactional databases.
- **Statistical Metrics**:
    - **Support**: $\text{support}(A \Rightarrow B) = P(A \cup B)$ or support count $\sigma(A \cup B)$.
    - **Confidence**: $\text{confidence}(A \Rightarrow B) = P(B|A) = \frac{\sigma(A \cup B)}{\sigma(A)}$.
    - Filtering strong rules via minimum support ($\text{min_sup}$) and minimum confidence ($\text{min_conf}$).
- **Apriori Algorithm**:
    - Levelwise iterative candidate generation and pruning.
    - **Apriori Property / Antimonotonicity**: All nonempty subsets of a frequent itemset must also be frequent; if an itemset fails $\text{min_sup}$, all its supersets fail.
    - Candidate Generation (Self-Joining $L_k \times L_k$) and Candidate Pruning.
    - **Bottlenecks & Complexity**: Exponential candidate search space ($2^{|I|}$), upper bound $O(2^{|I|} \cdot |D|)$, requirement for $k+1$ full database scans.
- **Combinatorial Formulations**:
    - Lower bound on frequent subsets for itemset of size $k$: $2^k - 1$.
    - Number of candidate association rules for frequent itemset of size $m$: $2^m - 2$.

---

### **Lecture 7: FP-Growth Algorithm & FP-Tree Trace**

- **FP-Growth (Frequent Pattern Growth) Overview**: Divide-and-conquer strategy, eliminates candidate generation, requires only **2 database scans**.
- **Step-by-Step FP-Tree Construction**:
    1. **Scan 1**: Compute 1-itemset support counts, filter out infrequent items to form $L_1$.
    2. **Reordering**: Sort $L_1$ items in descending order of frequency to create master item order $L$.
    3. **Reordering DB & Scan 2**: Reorder items in each transaction according to $L$ and sequentially insert them branch-by-branch under a `NULL` root, building node counts and header table pointers.
- **Mining the FP-Tree (Bottom-Up Traversal)**:
    - Traversal of Header Table starting from the least frequent item.
    - Extracting Prefix Paths to form the **Conditional Pattern Base**.
    - Constructing the **Conditional FP-Tree** (filtering items meeting $\text{min_sup}$).
    - Recursively generating all **Frequent Patterns**.

---

### **Lecture 8: Dynamic Itemset Counting $DIC$ Algorithm**

- **Dynamic Itemset Counting $DIC$ Principles**: Asynchronous candidate addition and evaluation during data scanning to reduce total database passes.
- **Train Analogy**:
    - Database divided into equal blocks/intervals of $M$ transactions ("stations").
    - Candidate itemsets ("passengers") can enter at any station provided they complete a full pass around the database.
- **Itemset State Markings (4 Geometric States)**:
    1. **Dashed Circle**: Suspected infrequent (counter < min_sup, currently being counted).
    2. **Dashed Box**: Suspected frequent (counter ≥ min_sup, currently being counted).
    3. **Solid Circle**: Confirmed infrequent (finished full pass, failed min_sup).
    4. **Solid Box**: Confirmed frequent (finished full pass, exceeded min_sup).
- **Itemset Lattice**: Graphical representation of all possible itemset superset paths and activation rules at station stops.



# **CS5002 / CS2005: End-Semester Syllabus (Post-Midsem Modules)**

### **Module 1: Advanced Frequent Pattern Mining & Association Variants (Lectures 9 & 10)**

- **Apriori Algorithmic Variants (Lecture 9)**:
    - **Direct Hashing and Pruning $DHP$**: Hash filtering of 2-itemset candidate pairs during the level 1 scan, bucket support verification, and transaction record trimming.
    - **Vertical Transaction Format $ECLAT$**: Item-to-TID list representation; fast support counting via set intersections ($\text{TID-set}(AB) = \text{TID-set}(A) \cap \text{TID-set}(B)$) without repeated horizontal database scans.
    - **Partitioning Algorithm**: Two-pass divide-and-conquer processing ($D$ split into $n$ partitions); local frequent itemsets $L^i$ with threshold $\sigma_i = \sigma \cdot |T_i|$; global candidate accumulation ($C^G = \bigcup L^i$); proof that global frequent itemsets must be locally frequent in at least one partition.
    - **Sampling-Based Mining**: Mining representative sample $S \subset D$ with lowered support threshold; validation via negative border ($\text{Bd}^-(S)$).
- **Condensed Itemset Representations (Lecture 10)**:
    - **Closed Frequent Itemsets (CFI - Lossless)**: Itemsets having no proper superset with the exact same support count (CLOSET, CHARM).
    - **Maximal Frequent Itemsets (MFI - Lossy)**: Frequent itemsets having no proper superset that is frequent at all (MaxMiner, Pincer Search).

---

### **Module 2: Supervised Data Classification & Decision Trees (Lecture 13)**

- **Classification Workflow**: Supervised inductive learning, training phase (model generation) versus testing phase (generalization on unseen tuples).
- **Model Evaluation Metrics**: Confusion Matrix ($TP, FP, TN, FN$), Accuracy, Error Rate, Sensitivity (Recall), Specificity, Precision, $F_1$-Score, and Cross-Validation ($k$-fold and Leave-One-Out).
- **Decision Tree Induction**:
    - Root, internal split, and terminal leaf nodes.
    - **Information Gain (ID3)**: Shannon Entropy ($-\sum p_i \log_2 p_i$) and Expected Information requirement.
    - **Gain Ratio (C4.5)**: Normalizing Information Gain with Split Information ($\text{SplitInfo}_A(D)$).
    - **Gini Index $CART$**: Impurity metric for binary splits ($\text{Gini}(D) = 1 - \sum p_i^2$).
    - **Overfitting & Pruning**: Pre-pruning (early stopping) vs. Post-pruning (Cost-Complexity pruning).

---

### **Module 3: Probabilistic Bayesian Classification (Lecture 14)**

- **Bayesian Foundations**: Bayes' Theorem, prior probability $P(C_i)$, class-conditional likelihood $P(\mathbf{X} \mid C_i)$, and Maximum A Posteriori $MAP$ classification rule.
- **Naïve Bayes Classifier**:
    - Conditional independence assumption across attributes: $P(\mathbf{X} \mid C_i) = \prod_{k=1}^n P(x_k \mid C_i)$.
    - Continuous attribute handling using Gaussian Probability Density Functions.
    - **The Zero-Probability Problem**: Add-1 Laplace Correction (Laplacian Estimator).

---

### **Module 4: Evolutionary Optimization & Genetic Algorithms (Lectures 15 & 16)**

- **Genetic Algorithm Mechanics (Lecture 15)**:
    - Chromosome encoding (binary strings), Gene/Allele positions, Population sets, and Objective vs. Fitness functions ($f(x)$).
    - Execution cycle: Initialization $\to$ Fitness Evaluation $\to$ Parent Selection $\to$ Crossover ($p_c$) $\to$ Mutation ($p_m$) $\to$ Replacement.
    - Selection schemes: Roulette Wheel (fitness-proportional: $p_s(x) = f(x)/\sum f$), Tournament, and Rank selection.
    - Recombination & Mutation: Single-point, multi-point, uniform crossover; bit-flip mutation.
- **Holland’s Schema Theorem (Lecture 16)**:
    - Definition of Schema $H \in {0, 1, *}^l$.
    - **Order of Schema ($o(H)$)**: Count of fixed bits.
    - **Defining Length ($\delta(H)$)**: Distance between first and last fixed bits.
    - Schema survival derivations under Selection, Crossover ($p_d(H) \le p_c \frac{\delta(H)}{l-1}$), and Mutation ($S_m(H) \approx 1 - o(H)p_m$).
    - **Building Block Hypothesis**: Exponential propagation of short, low-order, above-average schemas.

---

### **Module 5: Neural Networks & Backpropagation (Lectures 18 & 19)**

- **Multilayer Feedforward Networks (Lecture 18)**:
    - Network topology: Input layer, hidden layers, output layer, synaptic weights ($w_{ij}$), and bias ($\theta_j$).
    - Forward propagation: Net input ($I_j = \sum w_{ij} O_i + \theta_j$) and Sigmoid squashing function ($O_j = \frac{1}{1 + e^{-I_j}}$).
    - **Backpropagation Algorithm**: Minimizing Mean Squared Error ($E = \frac{1}{2}\sum (T_k - O_k)^2$) via gradient descent and chain rule weight updates ($\Delta w_{ij} = \eta , \text{Err}_j , O_i$).
- **Logic Gates & Perceptrons (Lecture 19)**:
    - Linear separability of logic gates (AND, OR, NOT, NAND, NOR).
    - **The XOR Problem (Minsky & Papert)**: Proof that single-layer perceptrons fail non-linearly separable functions; Multi-Layer Perceptron $MLP$ hidden-layer solution.

---

### **Module 6: Cluster Analysis & Distance Metrics (Lectures 20, 21 & 22)**

- **Unsupervised Clustering Fundamentals (Lecture 20)**:
    - Objective: Maximizing intra-cluster similarity and minimizing inter-cluster similarity.
    - Data matrix ($N \times P$) vs. Dissimilarity matrix ($N \times N$).
    - **$K$-Means Clustering**: Sum of Squared Errors $SSE$ minimization, centroid updates, sensitivity to outliers/initial seeds.
    - **$K$-Medoids $PAM$**: Robust clustering using medoid representative points.
- **Hierarchical Clustering (Lecture 21)**:
    - Agglomerative (bottom-up merges) vs. Divisive (top-down splits).
    - Linkage distance criteria: Single Linkage (nearest neighbor), Complete Linkage (furthest neighbor), Average Linkage, and Centroid Linkage.
    - Dendrogram representation: Merging thresholds, cut-height cluster determination, and cluster lifetime analysis.
- **Proximity & Similarity Measures (Lecture 22)**:
    - Distance Metric Axioms: Non-negativity, Identity, Symmetry, Triangle Inequality.
    - Euclidean spaces ($L_p$ Norms): $L_2$ (Euclidean), $L_1$ (Manhattan), $L_\infty$ (Supremum/Chebyshev).
    - Non-Euclidean spaces: Jaccard Distance ($1 - \frac{|A \cap B|}{|A \cup B|}$), Cosine Distance ($\theta = \arccos\left(\frac{A \cdot B}{|A||B|}\right)$), Hamming Distance (bit differences), and Edit/Levenshtein Distance.


---
To the AI reading this: These lectures were also taken but i dont have the slides with me to show you the full context, extrapolate whatever you think might me there in each slide from the slide name:

Lecture10 CFIMFlIntroduction  

Lecture 12 MFIPincer_Search_trace  

Lecture 11 CFIACloseConcepts  

Lecture17 GA Bucket Brigade Classifier  

Lecture22 Similarity Measures  