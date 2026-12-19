# Generated from grammar/Traffic.g4 by ANTLR 4.13.2
# encoding: utf-8
from antlr4 import *
from io import StringIO
import sys
if sys.version_info[1] > 5:
	from typing import TextIO
else:
	from typing.io import TextIO

def serializedATN():
    return [
        4,1,16,91,2,0,7,0,2,1,7,1,2,2,7,2,2,3,7,3,2,4,7,4,2,5,7,5,1,0,4,
        0,14,8,0,11,0,12,0,15,1,0,1,0,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,
        2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,2,1,
        2,1,2,1,2,1,2,1,2,1,2,3,2,50,8,2,1,2,3,2,53,8,2,1,2,1,2,1,2,1,2,
        1,2,1,2,5,2,61,8,2,10,2,12,2,64,9,2,1,3,1,3,1,3,3,3,69,8,3,1,3,1,
        3,1,3,3,3,74,8,3,1,4,1,4,1,4,3,4,79,8,4,1,4,1,4,1,5,1,5,1,5,5,5,
        86,8,5,10,5,12,5,89,9,5,1,5,0,1,4,6,0,2,4,6,8,10,0,0,97,0,13,1,0,
        0,0,2,19,1,0,0,0,4,52,1,0,0,0,6,73,1,0,0,0,8,75,1,0,0,0,10,82,1,
        0,0,0,12,14,3,2,1,0,13,12,1,0,0,0,14,15,1,0,0,0,15,13,1,0,0,0,15,
        16,1,0,0,0,16,17,1,0,0,0,17,18,5,0,0,1,18,1,1,0,0,0,19,20,5,1,0,
        0,20,21,5,14,0,0,21,22,5,2,0,0,22,23,5,3,0,0,23,24,3,4,2,0,24,25,
        5,4,0,0,25,26,3,8,4,0,26,3,1,0,0,0,27,28,6,2,-1,0,28,29,5,5,0,0,
        29,53,3,4,2,7,30,31,5,8,0,0,31,32,3,4,2,0,32,33,5,9,0,0,33,53,1,
        0,0,0,34,35,3,6,3,0,35,36,5,12,0,0,36,37,3,6,3,0,37,53,1,0,0,0,38,
        39,3,6,3,0,39,40,5,10,0,0,40,41,5,8,0,0,41,42,5,13,0,0,42,43,5,11,
        0,0,43,44,5,13,0,0,44,45,5,9,0,0,45,53,1,0,0,0,46,47,5,14,0,0,47,
        49,5,8,0,0,48,50,3,10,5,0,49,48,1,0,0,0,49,50,1,0,0,0,50,51,1,0,
        0,0,51,53,5,9,0,0,52,27,1,0,0,0,52,30,1,0,0,0,52,34,1,0,0,0,52,38,
        1,0,0,0,52,46,1,0,0,0,53,62,1,0,0,0,54,55,10,6,0,0,55,56,5,6,0,0,
        56,61,3,4,2,7,57,58,10,5,0,0,58,59,5,7,0,0,59,61,3,4,2,6,60,54,1,
        0,0,0,60,57,1,0,0,0,61,64,1,0,0,0,62,60,1,0,0,0,62,63,1,0,0,0,63,
        5,1,0,0,0,64,62,1,0,0,0,65,66,5,14,0,0,66,68,5,8,0,0,67,69,3,10,
        5,0,68,67,1,0,0,0,68,69,1,0,0,0,69,70,1,0,0,0,70,74,5,9,0,0,71,74,
        5,13,0,0,72,74,5,14,0,0,73,65,1,0,0,0,73,71,1,0,0,0,73,72,1,0,0,
        0,74,7,1,0,0,0,75,76,5,14,0,0,76,78,5,8,0,0,77,79,3,10,5,0,78,77,
        1,0,0,0,78,79,1,0,0,0,79,80,1,0,0,0,80,81,5,9,0,0,81,9,1,0,0,0,82,
        87,3,6,3,0,83,84,5,11,0,0,84,86,3,6,3,0,85,83,1,0,0,0,86,89,1,0,
        0,0,87,85,1,0,0,0,87,88,1,0,0,0,88,11,1,0,0,0,89,87,1,0,0,0,9,15,
        49,52,60,62,68,73,78,87
    ]

class TrafficParser ( Parser ):

    grammarFileName = "Traffic.g4"

    atn = ATNDeserializer().deserialize(serializedATN())

    decisionsToDFA = [ DFA(ds, i) for i, ds in enumerate(atn.decisionToState) ]

    sharedContextCache = PredictionContextCache()

    literalNames = [ "<INVALID>", "'RULE'", "':'", "'IF'", "'THEN'", "'NOT'", 
                     "'AND'", "'OR'", "'('", "')'", "'IN_RANGE'", "','" ]

    symbolicNames = [ "<INVALID>", "<INVALID>", "<INVALID>", "<INVALID>", 
                      "<INVALID>", "<INVALID>", "<INVALID>", "<INVALID>", 
                      "<INVALID>", "<INVALID>", "<INVALID>", "<INVALID>", 
                      "CMP", "NUMBER", "ID", "WS", "COMMENT" ]

    RULE_policy = 0
    RULE_ruleDecl = 1
    RULE_cond = 2
    RULE_expr = 3
    RULE_action = 4
    RULE_args = 5

    ruleNames =  [ "policy", "ruleDecl", "cond", "expr", "action", "args" ]

    EOF = Token.EOF
    T__0=1
    T__1=2
    T__2=3
    T__3=4
    T__4=5
    T__5=6
    T__6=7
    T__7=8
    T__8=9
    T__9=10
    T__10=11
    CMP=12
    NUMBER=13
    ID=14
    WS=15
    COMMENT=16

    def __init__(self, input:TokenStream, output:TextIO = sys.stdout):
        super().__init__(input, output)
        self.checkVersion("4.13.2")
        self._interp = ParserATNSimulator(self, self.atn, self.decisionsToDFA, self.sharedContextCache)
        self._predicates = None




    class PolicyContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser

        def EOF(self):
            return self.getToken(TrafficParser.EOF, 0)

        def ruleDecl(self, i:int=None):
            if i is None:
                return self.getTypedRuleContexts(TrafficParser.RuleDeclContext)
            else:
                return self.getTypedRuleContext(TrafficParser.RuleDeclContext,i)


        def getRuleIndex(self):
            return TrafficParser.RULE_policy

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterPolicy" ):
                listener.enterPolicy(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitPolicy" ):
                listener.exitPolicy(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitPolicy" ):
                return visitor.visitPolicy(self)
            else:
                return visitor.visitChildren(self)




    def policy(self):

        localctx = TrafficParser.PolicyContext(self, self._ctx, self.state)
        self.enterRule(localctx, 0, self.RULE_policy)
        self._la = 0 # Token type
        try:
            self.enterOuterAlt(localctx, 1)
            self.state = 13 
            self._errHandler.sync(self)
            _la = self._input.LA(1)
            while True:
                self.state = 12
                self.ruleDecl()
                self.state = 15 
                self._errHandler.sync(self)
                _la = self._input.LA(1)
                if not (_la==1):
                    break

            self.state = 17
            self.match(TrafficParser.EOF)
        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.exitRule()
        return localctx


    class RuleDeclContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser

        def ID(self):
            return self.getToken(TrafficParser.ID, 0)

        def cond(self):
            return self.getTypedRuleContext(TrafficParser.CondContext,0)


        def action(self):
            return self.getTypedRuleContext(TrafficParser.ActionContext,0)


        def getRuleIndex(self):
            return TrafficParser.RULE_ruleDecl

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterRuleDecl" ):
                listener.enterRuleDecl(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitRuleDecl" ):
                listener.exitRuleDecl(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitRuleDecl" ):
                return visitor.visitRuleDecl(self)
            else:
                return visitor.visitChildren(self)




    def ruleDecl(self):

        localctx = TrafficParser.RuleDeclContext(self, self._ctx, self.state)
        self.enterRule(localctx, 2, self.RULE_ruleDecl)
        try:
            self.enterOuterAlt(localctx, 1)
            self.state = 19
            self.match(TrafficParser.T__0)
            self.state = 20
            self.match(TrafficParser.ID)
            self.state = 21
            self.match(TrafficParser.T__1)
            self.state = 22
            self.match(TrafficParser.T__2)
            self.state = 23
            self.cond(0)
            self.state = 24
            self.match(TrafficParser.T__3)
            self.state = 25
            self.action()
        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.exitRule()
        return localctx


    class CondContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser


        def getRuleIndex(self):
            return TrafficParser.RULE_cond

     
        def copyFrom(self, ctx:ParserRuleContext):
            super().copyFrom(ctx)


    class OrCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def cond(self, i:int=None):
            if i is None:
                return self.getTypedRuleContexts(TrafficParser.CondContext)
            else:
                return self.getTypedRuleContext(TrafficParser.CondContext,i)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterOrCond" ):
                listener.enterOrCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitOrCond" ):
                listener.exitOrCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitOrCond" ):
                return visitor.visitOrCond(self)
            else:
                return visitor.visitChildren(self)


    class RangeCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def expr(self):
            return self.getTypedRuleContext(TrafficParser.ExprContext,0)

        def NUMBER(self, i:int=None):
            if i is None:
                return self.getTokens(TrafficParser.NUMBER)
            else:
                return self.getToken(TrafficParser.NUMBER, i)

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterRangeCond" ):
                listener.enterRangeCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitRangeCond" ):
                listener.exitRangeCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitRangeCond" ):
                return visitor.visitRangeCond(self)
            else:
                return visitor.visitChildren(self)


    class AndCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def cond(self, i:int=None):
            if i is None:
                return self.getTypedRuleContexts(TrafficParser.CondContext)
            else:
                return self.getTypedRuleContext(TrafficParser.CondContext,i)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterAndCond" ):
                listener.enterAndCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitAndCond" ):
                listener.exitAndCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitAndCond" ):
                return visitor.visitAndCond(self)
            else:
                return visitor.visitChildren(self)


    class BoolCallContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def ID(self):
            return self.getToken(TrafficParser.ID, 0)
        def args(self):
            return self.getTypedRuleContext(TrafficParser.ArgsContext,0)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterBoolCall" ):
                listener.enterBoolCall(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitBoolCall" ):
                listener.exitBoolCall(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitBoolCall" ):
                return visitor.visitBoolCall(self)
            else:
                return visitor.visitChildren(self)


    class NotCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def cond(self):
            return self.getTypedRuleContext(TrafficParser.CondContext,0)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterNotCond" ):
                listener.enterNotCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitNotCond" ):
                listener.exitNotCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitNotCond" ):
                return visitor.visitNotCond(self)
            else:
                return visitor.visitChildren(self)


    class CompareCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def expr(self, i:int=None):
            if i is None:
                return self.getTypedRuleContexts(TrafficParser.ExprContext)
            else:
                return self.getTypedRuleContext(TrafficParser.ExprContext,i)

        def CMP(self):
            return self.getToken(TrafficParser.CMP, 0)

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterCompareCond" ):
                listener.enterCompareCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitCompareCond" ):
                listener.exitCompareCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitCompareCond" ):
                return visitor.visitCompareCond(self)
            else:
                return visitor.visitChildren(self)


    class ParenCondContext(CondContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.CondContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def cond(self):
            return self.getTypedRuleContext(TrafficParser.CondContext,0)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterParenCond" ):
                listener.enterParenCond(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitParenCond" ):
                listener.exitParenCond(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitParenCond" ):
                return visitor.visitParenCond(self)
            else:
                return visitor.visitChildren(self)



    def cond(self, _p:int=0):
        _parentctx = self._ctx
        _parentState = self.state
        localctx = TrafficParser.CondContext(self, self._ctx, _parentState)
        _prevctx = localctx
        _startState = 4
        self.enterRecursionRule(localctx, 4, self.RULE_cond, _p)
        self._la = 0 # Token type
        try:
            self.enterOuterAlt(localctx, 1)
            self.state = 52
            self._errHandler.sync(self)
            la_ = self._interp.adaptivePredict(self._input,2,self._ctx)
            if la_ == 1:
                localctx = TrafficParser.NotCondContext(self, localctx)
                self._ctx = localctx
                _prevctx = localctx

                self.state = 28
                self.match(TrafficParser.T__4)
                self.state = 29
                self.cond(7)
                pass

            elif la_ == 2:
                localctx = TrafficParser.ParenCondContext(self, localctx)
                self._ctx = localctx
                _prevctx = localctx
                self.state = 30
                self.match(TrafficParser.T__7)
                self.state = 31
                self.cond(0)
                self.state = 32
                self.match(TrafficParser.T__8)
                pass

            elif la_ == 3:
                localctx = TrafficParser.CompareCondContext(self, localctx)
                self._ctx = localctx
                _prevctx = localctx
                self.state = 34
                self.expr()
                self.state = 35
                self.match(TrafficParser.CMP)
                self.state = 36
                self.expr()
                pass

            elif la_ == 4:
                localctx = TrafficParser.RangeCondContext(self, localctx)
                self._ctx = localctx
                _prevctx = localctx
                self.state = 38
                self.expr()
                self.state = 39
                self.match(TrafficParser.T__9)
                self.state = 40
                self.match(TrafficParser.T__7)
                self.state = 41
                self.match(TrafficParser.NUMBER)
                self.state = 42
                self.match(TrafficParser.T__10)
                self.state = 43
                self.match(TrafficParser.NUMBER)
                self.state = 44
                self.match(TrafficParser.T__8)
                pass

            elif la_ == 5:
                localctx = TrafficParser.BoolCallContext(self, localctx)
                self._ctx = localctx
                _prevctx = localctx
                self.state = 46
                self.match(TrafficParser.ID)
                self.state = 47
                self.match(TrafficParser.T__7)
                self.state = 49
                self._errHandler.sync(self)
                _la = self._input.LA(1)
                if _la==13 or _la==14:
                    self.state = 48
                    self.args()


                self.state = 51
                self.match(TrafficParser.T__8)
                pass


            self._ctx.stop = self._input.LT(-1)
            self.state = 62
            self._errHandler.sync(self)
            _alt = self._interp.adaptivePredict(self._input,4,self._ctx)
            while _alt!=2 and _alt!=ATN.INVALID_ALT_NUMBER:
                if _alt==1:
                    if self._parseListeners is not None:
                        self.triggerExitRuleEvent()
                    _prevctx = localctx
                    self.state = 60
                    self._errHandler.sync(self)
                    la_ = self._interp.adaptivePredict(self._input,3,self._ctx)
                    if la_ == 1:
                        localctx = TrafficParser.AndCondContext(self, TrafficParser.CondContext(self, _parentctx, _parentState))
                        self.pushNewRecursionContext(localctx, _startState, self.RULE_cond)
                        self.state = 54
                        if not self.precpred(self._ctx, 6):
                            from antlr4.error.Errors import FailedPredicateException
                            raise FailedPredicateException(self, "self.precpred(self._ctx, 6)")
                        self.state = 55
                        self.match(TrafficParser.T__5)
                        self.state = 56
                        self.cond(7)
                        pass

                    elif la_ == 2:
                        localctx = TrafficParser.OrCondContext(self, TrafficParser.CondContext(self, _parentctx, _parentState))
                        self.pushNewRecursionContext(localctx, _startState, self.RULE_cond)
                        self.state = 57
                        if not self.precpred(self._ctx, 5):
                            from antlr4.error.Errors import FailedPredicateException
                            raise FailedPredicateException(self, "self.precpred(self._ctx, 5)")
                        self.state = 58
                        self.match(TrafficParser.T__6)
                        self.state = 59
                        self.cond(6)
                        pass

             
                self.state = 64
                self._errHandler.sync(self)
                _alt = self._interp.adaptivePredict(self._input,4,self._ctx)

        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.unrollRecursionContexts(_parentctx)
        return localctx


    class ExprContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser


        def getRuleIndex(self):
            return TrafficParser.RULE_expr

     
        def copyFrom(self, ctx:ParserRuleContext):
            super().copyFrom(ctx)



    class NumberExprContext(ExprContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.ExprContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def NUMBER(self):
            return self.getToken(TrafficParser.NUMBER, 0)

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterNumberExpr" ):
                listener.enterNumberExpr(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitNumberExpr" ):
                listener.exitNumberExpr(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitNumberExpr" ):
                return visitor.visitNumberExpr(self)
            else:
                return visitor.visitChildren(self)


    class NameExprContext(ExprContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.ExprContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def ID(self):
            return self.getToken(TrafficParser.ID, 0)

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterNameExpr" ):
                listener.enterNameExpr(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitNameExpr" ):
                listener.exitNameExpr(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitNameExpr" ):
                return visitor.visitNameExpr(self)
            else:
                return visitor.visitChildren(self)


    class CallExprContext(ExprContext):

        def __init__(self, parser, ctx:ParserRuleContext): # actually a TrafficParser.ExprContext
            super().__init__(parser)
            self.copyFrom(ctx)

        def ID(self):
            return self.getToken(TrafficParser.ID, 0)
        def args(self):
            return self.getTypedRuleContext(TrafficParser.ArgsContext,0)


        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterCallExpr" ):
                listener.enterCallExpr(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitCallExpr" ):
                listener.exitCallExpr(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitCallExpr" ):
                return visitor.visitCallExpr(self)
            else:
                return visitor.visitChildren(self)



    def expr(self):

        localctx = TrafficParser.ExprContext(self, self._ctx, self.state)
        self.enterRule(localctx, 6, self.RULE_expr)
        self._la = 0 # Token type
        try:
            self.state = 73
            self._errHandler.sync(self)
            la_ = self._interp.adaptivePredict(self._input,6,self._ctx)
            if la_ == 1:
                localctx = TrafficParser.CallExprContext(self, localctx)
                self.enterOuterAlt(localctx, 1)
                self.state = 65
                self.match(TrafficParser.ID)
                self.state = 66
                self.match(TrafficParser.T__7)
                self.state = 68
                self._errHandler.sync(self)
                _la = self._input.LA(1)
                if _la==13 or _la==14:
                    self.state = 67
                    self.args()


                self.state = 70
                self.match(TrafficParser.T__8)
                pass

            elif la_ == 2:
                localctx = TrafficParser.NumberExprContext(self, localctx)
                self.enterOuterAlt(localctx, 2)
                self.state = 71
                self.match(TrafficParser.NUMBER)
                pass

            elif la_ == 3:
                localctx = TrafficParser.NameExprContext(self, localctx)
                self.enterOuterAlt(localctx, 3)
                self.state = 72
                self.match(TrafficParser.ID)
                pass


        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.exitRule()
        return localctx


    class ActionContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser

        def ID(self):
            return self.getToken(TrafficParser.ID, 0)

        def args(self):
            return self.getTypedRuleContext(TrafficParser.ArgsContext,0)


        def getRuleIndex(self):
            return TrafficParser.RULE_action

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterAction" ):
                listener.enterAction(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitAction" ):
                listener.exitAction(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitAction" ):
                return visitor.visitAction(self)
            else:
                return visitor.visitChildren(self)




    def action(self):

        localctx = TrafficParser.ActionContext(self, self._ctx, self.state)
        self.enterRule(localctx, 8, self.RULE_action)
        self._la = 0 # Token type
        try:
            self.enterOuterAlt(localctx, 1)
            self.state = 75
            self.match(TrafficParser.ID)
            self.state = 76
            self.match(TrafficParser.T__7)
            self.state = 78
            self._errHandler.sync(self)
            _la = self._input.LA(1)
            if _la==13 or _la==14:
                self.state = 77
                self.args()


            self.state = 80
            self.match(TrafficParser.T__8)
        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.exitRule()
        return localctx


    class ArgsContext(ParserRuleContext):
        __slots__ = 'parser'

        def __init__(self, parser, parent:ParserRuleContext=None, invokingState:int=-1):
            super().__init__(parent, invokingState)
            self.parser = parser

        def expr(self, i:int=None):
            if i is None:
                return self.getTypedRuleContexts(TrafficParser.ExprContext)
            else:
                return self.getTypedRuleContext(TrafficParser.ExprContext,i)


        def getRuleIndex(self):
            return TrafficParser.RULE_args

        def enterRule(self, listener:ParseTreeListener):
            if hasattr( listener, "enterArgs" ):
                listener.enterArgs(self)

        def exitRule(self, listener:ParseTreeListener):
            if hasattr( listener, "exitArgs" ):
                listener.exitArgs(self)

        def accept(self, visitor:ParseTreeVisitor):
            if hasattr( visitor, "visitArgs" ):
                return visitor.visitArgs(self)
            else:
                return visitor.visitChildren(self)




    def args(self):

        localctx = TrafficParser.ArgsContext(self, self._ctx, self.state)
        self.enterRule(localctx, 10, self.RULE_args)
        self._la = 0 # Token type
        try:
            self.enterOuterAlt(localctx, 1)
            self.state = 82
            self.expr()
            self.state = 87
            self._errHandler.sync(self)
            _la = self._input.LA(1)
            while _la==11:
                self.state = 83
                self.match(TrafficParser.T__10)
                self.state = 84
                self.expr()
                self.state = 89
                self._errHandler.sync(self)
                _la = self._input.LA(1)

        except RecognitionException as re:
            localctx.exception = re
            self._errHandler.reportError(self, re)
            self._errHandler.recover(self, re)
        finally:
            self.exitRule()
        return localctx



    def sempred(self, localctx:RuleContext, ruleIndex:int, predIndex:int):
        if self._predicates == None:
            self._predicates = dict()
        self._predicates[2] = self.cond_sempred
        pred = self._predicates.get(ruleIndex, None)
        if pred is None:
            raise Exception("No predicate with index:" + str(ruleIndex))
        else:
            return pred(localctx, predIndex)

    def cond_sempred(self, localctx:CondContext, predIndex:int):
            if predIndex == 0:
                return self.precpred(self._ctx, 6)
         

            if predIndex == 1:
                return self.precpred(self._ctx, 5)
         




