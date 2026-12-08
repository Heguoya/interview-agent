"""
Agent RAG Interview System
基于知识库的智能面试系统 - 本地关键词匹配版本
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import uuid
import os
import glob
import re
import random

app = FastAPI(title="Agent RAG Interview System", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class InterviewConfig(BaseModel):
    position: str = "Java Developer"
    level: str = "P6"
    tech_stack: List[str] = ["Java"]
    question_count: int = 5

class AnswerSubmit(BaseModel):
    answer: str

class KnowledgeBase:
    """知识库管理器 - 使用关键词匹配"""
    
    def __init__(self):
        self.question_data = []
        self.answer_data = []
        self.keyword_index = {}
    
    def load_knowledge_base(self, base_path):
        """加载知识库"""
        pattern = os.path.join(base_path, '**', '98-*.md')
        files = glob.glob(pattern, recursive=True)
        print(f"Found {len(files)} knowledge files")
        
        for filepath in files:
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    content = f.read()
                    self._parse_file(filepath, content)
            except Exception as e:
                print(f"Error loading {filepath}: {e}")
        
        self._build_keyword_index()
        print(f"Loaded {len(self.question_data)} questions and {len(self.answer_data)} answers")
    
    def _parse_file(self, filepath, content):
        """解析Markdown文件"""
        lines = content.split('\n')
        current_section = None
        current_question = None
        current_answer = None
        
        for line in lines:
            if line.startswith('## ') or line.startswith('### '):
                current_section = line.strip('# ')
            
            if line.strip().startswith(('1.', '2.', '3.', 'Q:', '问题', '- ')) and len(line.strip()) > 10:
                if current_question:
                    self.question_data.append({
                        'text': current_question.strip(),
                        'source': filepath,
                        'section': current_section
                    })
                current_question = line.strip()
            
            if line.strip().startswith(('A:', '答:', '答案', '解析', '总结')):
                if current_answer:
                    self.answer_data.append({
                        'text': current_answer.strip(),
                        'source': filepath,
                        'section': current_section
                    })
                current_answer = line.strip()
            
            if current_question and not line.strip().startswith(('1.', '2.', '3.', 'Q:', '问题', '- ')):
                current_question += '\n' + line
            
            if current_answer and not line.strip().startswith(('A:', '答:', '答案', '解析', '总结')):
                current_answer += '\n' + line
    
    def _build_keyword_index(self):
        """构建关键词索引"""
        for i, question in enumerate(self.question_data):
            keywords = self._extract_keywords(question['text'])
            for kw in keywords:
                if kw not in self.keyword_index:
                    self.keyword_index[kw] = []
                self.keyword_index[kw].append(i)
    
    def _extract_keywords(self, text):
        """提取关键词"""
        text = re.sub(r'[^\w\s]', '', text)
        words = text.split()
        return [w for w in words if len(w) > 2][:15]
    
    def search_questions(self, query, top_k=5):
        """搜索相关问题 - 使用关键词匹配"""
        query_keywords = self._extract_keywords(query)
        scores = {}
        
        for i, question in enumerate(self.question_data):
            question_keywords = self._extract_keywords(question['text'])
            match_count = len(set(query_keywords) & set(question_keywords))
            if match_count > 0:
                scores[i] = match_count
        
        sorted_indices = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)[:top_k]
        
        results = []
        for idx in sorted_indices:
            results.append({
                'score': scores[idx],
                'question': self.question_data[idx]['text'],
                'source': self.question_data[idx]['source'],
                'section': self.question_data[idx]['section']
            })
        
        return results
    
    def search_answers(self, query, top_k=3):
        """搜索相关答案"""
        query_keywords = self._extract_keywords(query)
        scores = {}
        
        for i, answer in enumerate(self.answer_data):
            answer_keywords = self._extract_keywords(answer['text'])
            match_count = len(set(query_keywords) & set(answer_keywords))
            if match_count > 0:
                scores[i] = match_count
        
        sorted_indices = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)[:top_k]
        
        results = []
        for idx in sorted_indices:
            results.append({
                'score': scores[idx],
                'answer': self.answer_data[idx]['text'],
                'source': self.answer_data[idx]['source'],
                'section': self.answer_data[idx]['section']
            })
        
        return results

class InterviewAgent:
    """面试Agent核心"""
    
    def __init__(self, knowledge_base):
        self.knowledge_base = knowledge_base
        self.interviews = {}
    
    def generate_questions(self, tech_stack, level, count):
        """根据技术栈生成问题"""
        questions = []
        
        for tech in tech_stack:
            search_results = self.knowledge_base.search_questions(tech, top_k=10)
            
            for result in search_results[:3]:
                questions.append({
                    'question': result['question'],
                    'category': tech,
                    'difficulty': self._get_difficulty(level),
                    'source': result['source']
                })
        
        if len(questions) < count:
            template_questions = self._generate_template_questions(tech_stack, level)
            questions.extend(template_questions)
        
        return random.sample(questions, min(count, len(questions))) if questions else self._generate_template_questions(tech_stack, level)[:count]
    
    def _get_difficulty(self, level):
        difficulty_map = {
            "P5": "easy",
            "P6": "medium",
            "P7": "hard",
            "Staff": "hard"
        }
        return difficulty_map.get(level, "medium")
    
    def _generate_template_questions(self, tech_stack, level):
        """模板问题生成"""
        templates = {
            "Java": [
                "请解释Java的{}机制及其应用场景",
                "请分析Java中{}和{}的区别",
                "请说明Java{}的实现原理",
            ],
            "JVM": [
                "请详细解释{}收集器的工作原理",
                "请分析JVM{}的调优策略",
                "请说明JVM内存模型的设计原理",
            ],
            "Spring": [
                "请分析Spring{}的实现原理",
                "请解释Spring{}和{}的整合方式",
                "请说明Spring IoC容器的工作机制",
            ],
            "Redis": [
                "请解释Redis{}的实现原理",
                "请设计一个基于Redis的{}系统",
                "请分析Redis缓存策略的设计",
            ],
            "MySQL": [
                "请分析MySQL{}的优化策略",
                "请设计一个高性能的MySQL{}方案",
                "请说明MySQL索引的设计原理",
            ],
            "Kafka": [
                "请解释Kafka{}的设计原理",
                "请设计一个基于Kafka的{}系统",
                "请分析Kafka消息传递机制",
            ],
            "System Design": [
                "请设计一个高可用的{}系统架构",
                "请分析{}系统的容错机制",
                "请说明分布式系统的设计原则",
            ],
            "Distributed": [
                "请解释分布式系统{}的实现原理",
                "请设计一个分布式{}系统",
                "请分析分布式一致性协议",
            ],
            "Go": [
                "请解释Go语言{}的特性",
                "请分析Go并发编程模型",
                "请说明Go内存管理机制",
            ],
            "Python": [
                "请解释Python{}的特性",
                "请分析Python并发编程方案",
                "请说明Python装饰器的实现原理",
            ],
            "Frontend": [
                "请解释Vue{}的实现原理",
                "请分析React{}的设计模式",
                "请说明前端性能优化策略",
            ],
            "Cloud Native": [
                "请解释Docker{}的原理",
                "请分析Kubernetes{}的设计",
                "请说明微服务架构设计原则",
            ],
        }
        
        options = {
            "Java": ["内存模型", "垃圾回收", "并发编程", "集合框架", "JDK特性"],
            "JVM": ["G1", "ZGC", "内存模型", "类加载", "JIT编译"],
            "Spring": ["IoC", "AOP", "事务管理", "Bean生命周期", "Spring Boot"],
            "Redis": ["数据结构", "持久化", "集群模式", "缓存策略", "分布式锁"],
            "MySQL": ["索引", "事务", "锁机制", "主从复制", "分库分表"],
            "Kafka": ["架构", "消息存储", "副本机制", "消费者", "分区策略"],
            "System Design": ["秒杀", "消息队列", "分布式存储", "微服务", "高可用"],
            "Distributed": ["CAP理论", "分布式锁", "分布式事务", "一致性协议", "共识算法"],
            "Go": ["Goroutine", "Channel", "并发模型", "内存模型", "接口设计"],
            "Python": ["GIL", "协程", "装饰器", "生成器", "垃圾回收"],
            "Frontend": ["响应式", "虚拟DOM", "状态管理", "路由", "组件化"],
            "Cloud Native": ["容器化", "编排", "服务网格", "CI/CD", "可观测性"],
        }
        
        questions = []
        for tech in tech_stack:
            if tech in templates and tech in options:
                for template in templates[tech]:
                    if template.count('{}') == 1:
                        for opt in options[tech]:
                            question = template.format(opt)
                            questions.append({
                                'question': question,
                                'category': tech,
                                'difficulty': self._get_difficulty(level),
                                'source': 'template'
                            })
                    elif template.count('{}') == 2:
                        for i, opt1 in enumerate(options[tech]):
                            for opt2 in options[tech][i+1:]:
                                question = template.format(opt1, opt2)
                                questions.append({
                                    'question': question,
                                    'category': tech,
                                    'difficulty': self._get_difficulty(level),
                                    'source': 'template'
                                })
        
        return questions
    
    def evaluate_answer(self, question, answer):
        """评估答案"""
        related_answers = self.knowledge_base.search_answers(question, top_k=3)
        
        score = 0
        feedback = []
        
        length_score = min(100, len(answer) // 5)
        score += length_score // 3
        
        keywords = self._extract_keywords(question)
        matched_keywords = [kw for kw in keywords if kw in answer]
        keyword_score = int((len(matched_keywords) / max(1, len(keywords))) * 40)
        score += keyword_score
        
        if related_answers:
            answer_text = '\n'.join([a['answer'] for a in related_answers])
            answer_keywords = self._extract_keywords(answer_text)
            answer_matched = [kw for kw in answer_keywords if kw in answer]
            content_score = int((len(answer_matched) / max(1, len(answer_keywords))) * 30)
            score += content_score
        
        if score >= 90:
            grade = "A"
        elif score >= 80:
            grade = "B"
        elif score >= 70:
            grade = "C"
        elif score >= 60:
            grade = "D"
        else:
            grade = "F"
        
        if keyword_score < 20:
            feedback.append(f"建议深入理解以下概念：{', '.join(set(keywords) - set(matched_keywords))}")
        if length_score < 20:
            feedback.append("回答可以更详细一些")
        
        reference_answer = related_answers[0]['answer'][:200] + "..." if related_answers and len(related_answers[0]['answer']) > 200 else (related_answers[0]['answer'] if related_answers else "参考答案：...")
        
        return {
            'score': score,
            'grade': grade,
            'feedback': '\n'.join(feedback) if feedback else '回答较好！',
            'reference_answer': reference_answer,
            'related_sources': [a['source'] for a in related_answers]
        }
    
    def _extract_keywords(self, text):
        text = re.sub(r'[^\w\s]', '', text)
        words = text.split()
        return [w for w in words if len(w) > 2][:10]
    
    def analyze_weaknesses(self, interview_data):
        """分析薄弱点"""
        weaknesses = []
        categories = {}
        
        for answer in interview_data['answers']:
            category = answer.get('category', 'General')
            score = answer['evaluation']['score']
            
            if category not in categories:
                categories[category] = []
            categories[category].append(score)
        
        for category, scores in categories.items():
            avg_score = sum(scores) / len(scores)
            if avg_score < 70:
                weaknesses.append({
                    'category': category,
                    'avg_score': int(avg_score),
                    'suggestion': f"建议加强{category}相关知识的学习",
                    'resources': self._find_resources(category)
                })
        
        return weaknesses
    
    def _find_resources(self, category):
        """查找相关学习资源"""
        resources = {
            "Java": ["01-language-runtime/java/foundation/", "01-language-runtime/java/concurrent/"],
            "JVM": ["01-language-runtime/java/jvm/"],
            "Spring": ["02-framework/spring/", "02-framework/spring-cloud/"],
            "Redis": ["03-data-middleware/02-nosql/redis/"],
            "MySQL": ["03-data-middleware/01-rdb/mysql/"],
            "Kafka": ["03-data-middleware/03-mq/kafka/"],
            "System Design": ["05-architecture/system-design/"],
            "Distributed": ["05-architecture/distributed-theory/"],
            "Go": ["01-language-runtime/golang/"],
            "Python": ["01-language-runtime/python/"],
            "Frontend": ["09-frontend-client/"],
            "Cloud Native": ["04-infrastructure/cloud-native/"],
        }
        return resources.get(category, [])

# 初始化知识库
knowledge_base = KnowledgeBase()
knowledge_base.load_knowledge_base(r"d:\Evan\study-project\interview")

# 初始化面试Agent
interview_agent = InterviewAgent(knowledge_base)

# API端点
@app.post("/api/interview/start")
async def start_interview(config: InterviewConfig):
    """开始面试"""
    interview_id = str(uuid.uuid4())
    
    questions = interview_agent.generate_questions(
        config.tech_stack,
        config.level,
        config.question_count
    )
    
    interview_agent.interviews[interview_id] = {
        'config': config.dict(),
        'questions': questions,
        'current_index': 0,
        'answers': [],
        'status': 'in_progress'
    }
    
    return {
        'interview_id': interview_id,
        'status': 'in_progress',
        'config': config.dict(),
        'questions': questions,
        'current_question': questions[0] if questions else None,
        'total_questions': len(questions)
    }

@app.get("/api/interview/{interview_id}/question")
async def get_question(interview_id: str):
    """获取当前问题"""
    if interview_id not in interview_agent.interviews:
        raise HTTPException(status_code=404, detail="面试不存在")
    
    interview = interview_agent.interviews[interview_id]
    idx = interview['current_index']
    
    if idx >= len(interview['questions']):
        return {'status': 'completed'}
    
    return {
        'question_index': idx,
        'question': interview['questions'][idx]['question'],
        'category': interview['questions'][idx]['category'],
        'difficulty': interview['questions'][idx]['difficulty'],
        'total_questions': len(interview['questions'])
    }

@app.post("/api/interview/{interview_id}/answer")
async def submit_answer(interview_id: str, answer: AnswerSubmit):
    """提交答案"""
    if interview_id not in interview_agent.interviews:
        raise HTTPException(status_code=404, detail="面试不存在")
    
    interview = interview_agent.interviews[interview_id]
    idx = interview['current_index']
    
    if idx >= len(interview['questions']):
        raise HTTPException(status_code=400, detail="面试已结束")
    
    question = interview['questions'][idx]['question']
    evaluation = interview_agent.evaluate_answer(question, answer.answer)
    
    interview['answers'].append({
        'question_index': idx,
        'question': question,
        'answer': answer.answer,
        'category': interview['questions'][idx]['category'],
        'evaluation': evaluation
    })
    
    interview['current_index'] += 1
    
    if interview['current_index'] >= len(interview['questions']):
        interview['status'] = 'completed'
    
    return {
        'question_index': idx,
        **evaluation,
        'has_next': interview['current_index'] < len(interview['questions'])
    }

@app.get("/api/interview/{interview_id}/summary")
async def get_summary(interview_id: str):
    """获取面试总结"""
    if interview_id not in interview_agent.interviews:
        raise HTTPException(status_code=404, detail="面试不存在")
    
    interview = interview_agent.interviews[interview_id]
    
    if interview['status'] != 'completed':
        raise HTTPException(status_code=400, detail="面试尚未完成")
    
    total_score = sum(a['evaluation']['score'] for a in interview['answers'])
    avg_score = int(total_score / len(interview['answers']))
    
    if avg_score >= 90:
        overall_grade = "A"
    elif avg_score >= 80:
        overall_grade = "B"
    elif avg_score >= 70:
        overall_grade = "C"
    elif avg_score >= 60:
        overall_grade = "D"
    else:
        overall_grade = "F"
    
    weaknesses = interview_agent.analyze_weaknesses(interview)
    
    return {
        'interview_id': interview_id,
        'status': 'completed',
        'total_score': avg_score,
        'overall_grade': overall_grade,
        'detailed_results': [{
            'question_index': a['question_index'],
            'question': a['question'][:50] + '...',
            'score': a['evaluation']['score'],
            'grade': a['evaluation']['grade']
        } for a in interview['answers']],
        'weaknesses': weaknesses,
        'recommendations': [w['suggestion'] for w in weaknesses] + ['继续加油！']
    }

@app.get("/api/search/knowledge")
async def search_knowledge(query: str, top_k: int = 5):
    """搜索知识库"""
    questions = knowledge_base.search_questions(query, top_k)
    answers = knowledge_base.search_answers(query, top_k)
    
    return {
        'questions': questions,
        'answers': answers
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)